from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass
from functools import cache
from importlib import resources
from typing import TYPE_CHECKING, TypedDict

from a2kay.services.search.index.conn import (
    SearchConnection,
    as_float,
    as_int,
    as_str,
    as_text,
    json_list,
    vec_bytes,
)
from a2kay.services.search.match import FTS_TOKENIZE, Tokens, boundary_pattern, fts_terms

if TYPE_CHECKING:
    from collections.abc import Collection, Sequence

    from a2kay.core.sensitivity import Visibility

LEX_TERMS = 25


_GROUP = "coalesce(c.node_uri, c.file)"

_FROM_MATCH = "FROM search_fts JOIN search_chunks c ON c.cid = search_fts.rowid WHERE search_fts MATCH ?"


@dataclass(frozen=True)
class GroupMatch:
    """One entity (or non-entity file) that satisfied every constraint of a query.

    ``score`` sums each constraint's best BM25 score in the entity, ``best_cid`` is the
    chunk with the highest summed score, ``hits`` is how many of its chunks matched at
    least one constraint.
    """

    key: str
    best_cid: int
    score: float
    hits: int
    top: tuple[int, ...] = ()


def _grouped(key: str, per_constraint: Sequence[dict[str, dict[int, float]]]) -> GroupMatch:
    chunk_scores: dict[int, float] = {}
    for groups in per_constraint:
        for cid, score in groups[key].items():
            chunk_scores[cid] = chunk_scores.get(cid, 0.0) + score
    top = sorted(chunk_scores, key=lambda c: (-chunk_scores[c], c))
    score = sum(max(groups[key].values()) for groups in per_constraint)
    return GroupMatch(key=key, best_cid=top[0], score=score, hits=len(chunk_scores), top=tuple(top[:2]))


_PARTIAL_MIN_TERMS = 3


def _words(*names: str) -> frozenset[str]:
    folder = resources.files("a2kay.services.search")
    return frozenset(w for name in names for w in folder.joinpath(name).read_text(encoding="utf-8").split() if w)


@cache
def _function_words() -> frozenset[str]:
    return _words("stopwords_en.txt", "stopwords_ru.txt")


@cache
def _question_words() -> frozenset[str]:
    return _words("stopwords_question.txt")


def _stopwords(*texts: str) -> frozenset[str]:
    every = _function_words() | _question_words()
    return every if any(fts_terms(t, every) for t in texts) else _function_words()


def _match_all(terms: Sequence[str]) -> str:
    return " ".join(f'"{t}"' for t in terms)


def _match_any(terms: Sequence[str]) -> str:
    return " OR ".join(f'"{t}"' for t in terms)


def _phrase(terms: Sequence[str]) -> str:
    return '"' + " ".join(terms) + '"'


class ChunkRow(TypedDict):
    """One chunk as the index holds it (:meth:`SearchReads.chunk`)."""

    node_uri: str | None
    type_: str | None
    file: str
    line: int
    body: str
    section: str | None
    attachment: str | None


@cache
def _compiled(pattern: str) -> re.Pattern[str]:
    return re.compile(pattern)


def _unique(terms: Sequence[str]) -> list[str]:
    return list(dict.fromkeys(terms))


def _filter(kinds: Collection[str] | None, visibility: Visibility, within: Collection[str] | None = None) -> tuple[str, list[object]]:
    where = " AND c.sens <= ?"
    params: list[object] = [visibility.ceiling]
    if kinds:
        where += f" AND c.type IN ({', '.join('?' * len(kinds))})"
        params.extend(kinds)
    if within is not None:
        where += f" AND {_GROUP} IN (SELECT value FROM json_each(?))"  # noqa: S608
        params.append(json_list(within))
    return where, params


class SearchReads(SearchConnection):
    def lex_terms(self, query: str) -> list[str]:
        terms = _unique(fts_terms(query, _stopwords(query)))
        if len(terms) <= LEX_TERMS or not self._table_exists("search_fts"):
            return terms
        with self._stem_lock:
            if self._stemmer is None:
                self._stemmer = Tokens(FTS_TOKENIZE)
        stems = {t: cut[0] for t, cut in zip(terms, self._stemmer.cut(terms), strict=True) if cut}
        docs: dict[str, int] = {}
        for stem in set(stems.values()):
            row = self._row("SELECT doc FROM temp.search_vocab WHERE term = ?", [stem])
            if row is not None:
                docs[stem] = as_int(row[0])
        present = [t for t in terms if t in stems and stems[t] in docs]
        keep = set(sorted(present, key=lambda t: docs[stems[t]])[:LEX_TERMS])
        return [t for t in terms if t in keep]

    def lex(
        self, query: str, n: int, *, visibility: Visibility, kinds: Collection[str] | None = None, within: Collection[str] | None = None
    ) -> list[tuple[int, float]]:
        terms = self.lex_terms(query)
        if not terms or not self._table_exists():
            return []
        where, kind_params = _filter(kinds, visibility, within)
        rows = self._rows(
            f"SELECT c.cid, -bm25(search_fts) AS score {_FROM_MATCH}{where} ORDER BY score DESC, c.cid LIMIT ?",
            [_match_any(terms), *kind_params, n],
        )
        return [(as_int(r[0]), as_float(r[1])) for r in rows]

    def lex_all(self, query: str, n: int, *, visibility: Visibility, within: Collection[str] | None = None) -> list[tuple[int, float]]:
        terms = _unique(fts_terms(query, _stopwords(query)))
        if not terms or not self._table_exists():
            return []
        where, params = _filter(None, visibility, within)
        rows = self._rows(
            f"SELECT c.cid, -bm25(search_fts) AS score {_FROM_MATCH}{where} ORDER BY score DESC, c.cid LIMIT ?",
            [_match_all(terms), *params, n],
        )
        return [(as_int(r[0]), as_float(r[1])) for r in rows]

    @staticmethod
    def constraining(words: Sequence[str]) -> list[str]:
        stop = _stopwords(*words)
        return [w for w in words if fts_terms(w, stop)]

    def matches(
        self, words: Sequence[str], exact: Sequence[str], *, visibility: Visibility, kinds: Collection[str] | None = None
    ) -> list[GroupMatch]:
        per_constraint = [groups for _, groups in self._constraints(words, exact, kinds=kinds, visibility=visibility)]
        if not per_constraint:
            return []
        keys = set(per_constraint[0]).intersection(*per_constraint[1:])
        out = [_grouped(key, per_constraint) for key in keys]
        out.sort(key=lambda m: (-m.score, m.key))
        return out

    def partial_matches(
        self, words: Sequence[str], exact: Sequence[str], *, visibility: Visibility
    ) -> list[tuple[GroupMatch, tuple[str, ...]]]:
        found = self._constraints(words, exact, kinds=None, visibility=visibility)
        if len(found) < _PARTIAL_MIN_TERMS:
            return []
        least = len(found) // 2 + 1
        held = Counter(key for _, groups in found for key in groups)
        out = [
            (_grouped(key, [groups for _, groups in found if key in groups]), tuple(term for term, groups in found if key not in groups))
            for key, count in held.items()
            if least <= count < len(found)
        ]
        out.sort(key=lambda pair: (len(pair[1]), -pair[0].score, pair[0].key))
        return out

    def _constraints(
        self, words: Sequence[str], exact: Sequence[str], *, kinds: Collection[str] | None, visibility: Visibility
    ) -> list[tuple[str, dict[str, dict[int, float]]]]:
        if not self._table_exists():
            return []
        stop = _stopwords(*words)
        out: list[tuple[str, dict[str, dict[int, float]]]] = []
        for term in words:
            terms = fts_terms(term, stop)
            if terms:
                out.append((term, self._bm25_groups(_match_all(terms), kinds=kinds, visibility=visibility, pattern=None)))
        for term in exact:
            terms = fts_terms(term, ())
            if terms:
                out.append((term, self._bm25_groups(_phrase(terms), kinds=kinds, visibility=visibility, pattern=boundary_pattern(term))))
            else:
                out.append((term, self._scan_groups(term, kinds=kinds, visibility=visibility)))
        return out

    def lex_groups(self, query: str, n: int, *, visibility: Visibility, kinds: Collection[str] | None = None) -> list[GroupMatch]:
        terms = self.lex_terms(query)
        if not terms or not self._table_exists():
            return []
        where, kind_params = _filter(kinds, visibility)
        rows = self._rows(
            f"WITH hit AS MATERIALIZED (SELECT c.cid, {_GROUP} AS key, -bm25(search_fts) AS score {_FROM_MATCH}{where}) "  # noqa: S608
            f"SELECT key, cid, max(score), count(*) FROM hit GROUP BY key ORDER BY max(score) DESC, key LIMIT ?",
            [_match_any(terms), *kind_params, n],
        )
        return [GroupMatch(key=as_str(r[0]), best_cid=as_int(r[1]), score=as_float(r[2]), hits=as_int(r[3])) for r in rows]

    def keys_of(self, cids: Collection[int]) -> dict[int, str]:
        if not cids:
            return {}
        rows = self._rows(
            f"SELECT c.cid, {_GROUP} FROM search_chunks c WHERE c.cid IN (SELECT value FROM json_each(?))",  # noqa: S608
            [json_list(cids)],
        )
        return {as_int(r[0]): as_str(r[1]) for r in rows}

    def cosine_by_key(self, qemb: list[float], keys: Collection[str], *, visibility: Visibility) -> dict[str, float]:
        if not keys:
            return {}
        rows = self._rows(
            f"SELECT {_GROUP} AS key, max(1.0 - vec_distance_cosine(c.emb, ?)) FROM search_chunks c "  # noqa: S608
            f"WHERE {_GROUP} IN (SELECT value FROM json_each(?)) AND c.emb IS NOT NULL AND c.sens <= ? GROUP BY key",
            [vec_bytes(qemb), json_list(keys), visibility.ceiling],
        )
        return {as_str(r[0]): as_float(r[1]) for r in rows}

    def _bm25_groups(
        self, match: str, *, kinds: Collection[str] | None, visibility: Visibility, pattern: str | None
    ) -> dict[str, dict[int, float]]:
        where, kind_params = _filter(kinds, visibility)
        body = ", c.body" if pattern is not None else ""
        rows = self._rows(
            f"SELECT c.cid, {_GROUP} AS key, -bm25(search_fts){body} {_FROM_MATCH}{where}",
            [match, *kind_params],
        )
        out: dict[str, dict[int, float]] = {}
        rx = _compiled(pattern) if pattern is not None else None
        for row in rows:
            if rx is not None and not rx.search(as_str(row[3])):
                continue
            out.setdefault(as_str(row[1]), {})[as_int(row[0])] = as_float(row[2])
        return out

    def _scan_groups(self, term: str, *, kinds: Collection[str] | None, visibility: Visibility) -> dict[str, dict[int, float]]:
        where, kind_params = _filter(kinds, visibility)
        rows = self._rows(
            f"SELECT c.cid, {_GROUP} AS key, c.body FROM search_chunks c WHERE instr(lower(c.body), ?) > 0{where}",  # noqa: S608
            [term.split(maxsplit=1)[0].lower(), *kind_params],
        )
        rx = _compiled(boundary_pattern(term))
        out: dict[str, dict[int, float]] = {}
        for cid, key, text in rows:
            if rx.search(as_str(text)):
                out.setdefault(as_str(key), {})[as_int(cid)] = 1.0
        return out

    def text_for(self, node_uri: str) -> str:
        if not self._table_exists():
            return ""
        rows = self._rows("SELECT body FROM search_chunks WHERE node_uri = ? ORDER BY cid", [node_uri])
        return "\n".join(str(r[0]) for r in rows if r[0])

    def vec(
        self,
        qemb: list[float],
        n: int,
        *,
        visibility: Visibility,
        kinds: Collection[str] | None = None,
        within: Collection[str] | None = None,
    ) -> list[tuple[int, float]]:
        where, kind_params = _filter(kinds, visibility, within)
        rows = self._rows(
            f"SELECT c.cid, 1.0 - vec_distance_cosine(c.emb, ?) AS s FROM search_chunks c "  # noqa: S608
            f"WHERE c.emb IS NOT NULL{where} ORDER BY s DESC LIMIT ?",
            [vec_bytes(qemb), *kind_params, n],
        )
        return [(as_int(r[0]), as_float(r[1])) for r in rows]

    def chunk(self, cid: int) -> ChunkRow | None:
        row = self._row("SELECT node_uri, type, file, line, body, section, attachment FROM search_chunks WHERE cid = ?", [cid])
        if row is None:
            return None
        return ChunkRow(
            node_uri=as_text(row[0]),
            type_=as_text(row[1]),
            file=as_str(row[2]),
            line=as_int(row[3]),
            body=as_str(row[4]),
            section=as_text(row[5]),
            attachment=as_text(row[6]),
        )

    def best_by_key(self, qemb: list[float] | None, keys: Collection[str], *, visibility: Visibility) -> dict[str, int]:
        if not keys:
            return {}
        best: dict[str, tuple[float, int]] = {}
        if qemb is not None:
            rows = self._rows(
                f"SELECT {_GROUP} AS key, c.cid, 1.0 - vec_distance_cosine(c.emb, ?) FROM search_chunks c "  # noqa: S608
                f"WHERE {_GROUP} IN (SELECT value FROM json_each(?)) AND c.emb IS NOT NULL AND c.sens <= ?",
                [vec_bytes(qemb), json_list(keys), visibility.ceiling],
            )
            for key, cid, sim in rows:
                if as_str(key) not in best or as_float(sim) > best[as_str(key)][0]:
                    best[as_str(key)] = (as_float(sim), as_int(cid))
        out = {k: cid for k, (_s, cid) in best.items()}
        rest = [k for k in keys if k not in out]
        if rest:
            rows = self._rows(
                f"SELECT {_GROUP} AS key, min(c.cid) FROM search_chunks c WHERE {_GROUP} IN (SELECT value FROM json_each(?)) "  # noqa: S608
                "AND c.sens <= ? GROUP BY key",
                [json_list(rest), visibility.ceiling],
            )
            out.update({as_str(r[0]): as_int(r[1]) for r in rows})
        return out
