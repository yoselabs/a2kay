"""The read paths of the search index: keyword (BM25), every-word, partial and dense (cosine) matches, by chunk or by entity.

Split from :mod:`a2kay.services.search.index`. :class:`SearchReads` is every question a query asks of the chunk table;
what writes the table is :class:`~a2kay.services.search.index.SearchStore`, which extends it.
"""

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

#: Most terms an any-word query asks for: the rarest, as Lucene's MoreLikeThis does. FTS5
#: scores every matching row, and a whole document's common words match nearly all of
#: them (364 ms against 36 ms on DuckDB for a 4k-char text, sqlite-search D6).
LEX_TERMS = 25


#: How a chunk groups into a hit: its entity, or its file when it has none.
_GROUP = "coalesce(c.node_uri, c.file)"

#: Join the FTS hits to their chunk rows.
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
    #: Its best chunks, best first: what a row shows as passages.
    top: tuple[int, ...] = ()


def _grouped(key: str, per_constraint: Sequence[dict[str, dict[int, float]]]) -> GroupMatch:
    """One group's match over the constraints it holds: each constraint's best score summed,
    its chunks ranked by their summed scores."""
    chunk_scores: dict[int, float] = {}
    for groups in per_constraint:
        for cid, score in groups[key].items():
            chunk_scores[cid] = chunk_scores.get(cid, 0.0) + score
    top = sorted(chunk_scores, key=lambda c: (-chunk_scores[c], c))
    score = sum(max(groups[key].values()) for groups in per_constraint)
    return GroupMatch(key=key, best_cid=top[0], score=score, hits=len(chunk_scores), top=tuple(top[:2]))


#: The fewest terms a text has for a partial match to mean anything: of two, "most" is both.
_PARTIAL_MIN_TERMS = 3


def _words(*names: str) -> frozenset[str]:
    folder = resources.files("a2kay.services.search")
    return frozenset(w for name in names for w in folder.joinpath(name).read_text(encoding="utf-8").split() if w)


@cache
def _function_words() -> frozenset[str]:
    """The English stopwords (the list DuckDB's FTS shipped with) and the Russian ones."""
    return _words("stopwords_en.txt", "stopwords_ru.txt")


@cache
def _question_words() -> frozenset[str]:
    """The verbs a question wraps its topic in ("what did we decide about", "что мы решили про")."""
    return _words("stopwords_question.txt")


def _stopwords(*texts: str) -> frozenset[str]:
    """The words a query drops before it counts terms: the function words and, when ``texts`` hold a
    word besides them, the question verbs. A lone "decided" is a word to look for, not boilerplate.
    The index keeps them all: a phrase matches as written."""
    every = _function_words() | _question_words()
    return every if any(fts_terms(t, every) for t in texts) else _function_words()


def _match_all(terms: Sequence[str]) -> str:
    """An FTS5 query requiring every term; each quoted so no term reads as syntax."""
    return " ".join(f'"{t}"' for t in terms)


def _match_any(terms: Sequence[str]) -> str:
    return " OR ".join(f'"{t}"' for t in terms)


def _phrase(terms: Sequence[str]) -> str:
    """An FTS5 phrase: the terms adjacent and in order."""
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
    """``AND c.sens <= ?`` — every read is cut to what the caller may see before it is
    ranked (entity-sensitivity D7) — then ``AND c.type IN (...)`` when kinds are named, and
    the keys ``within`` names when a caller's filters already chose the entities."""
    where = " AND c.sens <= ?"
    params: list[object] = [visibility.ceiling]
    if kinds:
        where += f" AND c.type IN ({', '.join('?' * len(kinds))})"
        params.extend(kinds)
    if within is not None:
        where += f" AND {_GROUP} IN (SELECT value FROM json_each(?))"  # noqa: S608 — a constant; the keys bind
        params.append(json_list(within))
    return where, params


class SearchReads(SearchConnection):
    """Every read of the chunk table: what a query's keywords, words and vector find, and the chunks it names."""

    def lex_terms(self, query: str) -> list[str]:
        """The terms an any-word query of ``query`` asks for, in the order they occur.

        Every term when there are at most :data:`LEX_TERMS`; otherwise the
        :data:`LEX_TERMS` held by the fewest chunks (by stem), and none the index lacks.
        """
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
        """Top-``n`` any-word BM25 hits, optionally restricted to chunks of the named kinds.

        ``kinds`` exists for a caller that is looking for one kind of row and would
        otherwise have its hits crowded out of the top ``n`` by everything else —
        the evidence matcher wants assessment chunks only, and a document-text query
        returns mostly body chunks.
        """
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
        """Top-``n`` BM25 hits on chunks that hold every word of ``query`` — one passage, not
        one entity: a long document that holds the words in different sections is not here."""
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
        """The ``words`` that narrow a search: a function word (``what``, ``is``) constrains nothing, so it is never the
        word a miss is blamed on (a2kay-6cwt readability run)."""
        stop = _stopwords(*words)
        return [w for w in words if fts_terms(w, stop)]

    def matches(
        self, words: Sequence[str], exact: Sequence[str], *, visibility: Visibility, kinds: Collection[str] | None = None
    ) -> list[GroupMatch]:
        """Every entity in which every word and every exact term occurs (grep -l -w).

        A word is a conjunctive, stemmed BM25 match. An exact term (an id, a date, a
        quoted phrase) is an FTS5 phrase, narrowed by a word-boundary regex over its
        candidates only. The AND is across the entity, not within one chunk: the words of
        "Fabrikam supported" may sit in two sections. Best score first; ties by key.
        """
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
        """The entities holding most of a text's terms but not all, each with the terms it lacks.

        Only for a text of three terms or more, and "most" is more than half: two of three,
        three of four or five. Fewest lacking first, then best score; ties by key. What a
        question that no entity holds whole ranks before anything only close in meaning.
        """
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
        """Each term of a text that constrains anything, with its matching chunks by group key."""
        if not self._table_exists():
            return []
        stop = _stopwords(*words)
        out: list[tuple[str, dict[str, dict[int, float]]]] = []
        for term in words:
            terms = fts_terms(term, stop)
            if terms:  # a stopword alone constrains nothing
                out.append((term, self._bm25_groups(_match_all(terms), kinds=kinds, visibility=visibility, pattern=None)))
        for term in exact:
            # Stopwords stay in a phrase: the index holds them, so `plan of record` is
            # matched as written, and the regex then only checks the boundaries.
            terms = fts_terms(term, ())
            if terms:
                out.append((term, self._bm25_groups(_phrase(terms), kinds=kinds, visibility=visibility, pattern=boundary_pattern(term))))
            else:
                out.append((term, self._scan_groups(term, kinds=kinds, visibility=visibility)))
        return out

    def lex_groups(self, query: str, n: int, *, visibility: Visibility, kinds: Collection[str] | None = None) -> list[GroupMatch]:
        """Top-``n`` entities by any-word BM25 ("more like this"), best chunk each."""
        terms = self.lex_terms(query)
        if not terms or not self._table_exists():
            return []
        where, kind_params = _filter(kinds, visibility)
        # SQLite's documented bare-column rule: with one max(), `cid` comes from the row
        # that holds it — DuckDB's arg_max(cid, score). MATERIALIZED keeps bm25() in
        # the MATCH query; flattened into the GROUP BY it has no FTS context.
        rows = self._rows(
            f"WITH hit AS MATERIALIZED (SELECT c.cid, {_GROUP} AS key, -bm25(search_fts) AS score {_FROM_MATCH}{where}) "  # noqa: S608 — constants and `?` placeholders only
            f"SELECT key, cid, max(score), count(*) FROM hit GROUP BY key ORDER BY max(score) DESC, key LIMIT ?",
            [_match_any(terms), *kind_params, n],
        )
        return [GroupMatch(key=as_str(r[0]), best_cid=as_int(r[1]), score=as_float(r[2]), hits=as_int(r[3])) for r in rows]

    def keys_of(self, cids: Collection[int]) -> dict[int, str]:
        """The group key (entity, else file) of each chunk."""
        if not cids:
            return {}
        rows = self._rows(
            f"SELECT c.cid, {_GROUP} FROM search_chunks c WHERE c.cid IN (SELECT value FROM json_each(?))",  # noqa: S608 — `_GROUP` is a constant
            [json_list(cids)],
        )
        return {as_int(r[0]): as_str(r[1]) for r in rows}

    def cosine_by_key(self, qemb: list[float], keys: Collection[str], *, visibility: Visibility) -> dict[str, float]:
        """Each key's best chunk cosine to ``qemb`` — ranks a text tier semantically."""
        if not keys:
            return {}
        rows = self._rows(
            f"SELECT {_GROUP} AS key, max(1.0 - vec_distance_cosine(c.emb, ?)) FROM search_chunks c "  # noqa: S608 — constants only; values bind
            f"WHERE {_GROUP} IN (SELECT value FROM json_each(?)) AND c.emb IS NOT NULL AND c.sens <= ? GROUP BY key",
            [vec_bytes(qemb), json_list(keys), visibility.ceiling],
        )
        return {as_str(r[0]): as_float(r[1]) for r in rows}

    def _bm25_groups(
        self, match: str, *, kinds: Collection[str] | None, visibility: Visibility, pattern: str | None
    ) -> dict[str, dict[int, float]]:
        """Chunks matching the FTS5 query ``match`` (and ``pattern``), by group key."""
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
        """An exact term with no index terms at all: a filtered full scan."""
        where, kind_params = _filter(kinds, visibility)
        rows = self._rows(
            f"SELECT c.cid, {_GROUP} AS key, c.body FROM search_chunks c WHERE instr(lower(c.body), ?) > 0{where}",  # noqa: S608 — constants and `?` placeholders only
            [term.split(maxsplit=1)[0].lower(), *kind_params],
        )
        rx = _compiled(boundary_pattern(term))
        out: dict[str, dict[int, float]] = {}
        for cid, key, text in rows:
            if rx.search(as_str(text)):
                out.setdefault(as_str(key), {})[as_int(cid)] = 1.0
        return out

    def text_for(self, node_uri: str) -> str:
        """The indexed text of one entity's own chunks, joined (inline-item rows excluded).

        The evidence matcher queries WITH a document's text instead of once per open
        statement, so it needs that text back out of the index rather than re-reading
        and re-chunking the file.
        """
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
        """Top-``n`` chunks by cosine similarity. A chunk not embedded yet is not ranked
        here; the lexical leg still reaches it."""
        where, kind_params = _filter(kinds, visibility, within)
        rows = self._rows(
            f"SELECT c.cid, 1.0 - vec_distance_cosine(c.emb, ?) AS s FROM search_chunks c "  # noqa: S608 — `where` is `?` placeholders; values bind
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
        """Each key's chunk nearest ``qemb``; without a vector (or an embedded chunk), its first chunk."""
        if not keys:
            return {}
        best: dict[str, tuple[float, int]] = {}
        if qemb is not None:
            rows = self._rows(
                f"SELECT {_GROUP} AS key, c.cid, 1.0 - vec_distance_cosine(c.emb, ?) FROM search_chunks c "  # noqa: S608 — constants only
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
                f"SELECT {_GROUP} AS key, min(c.cid) FROM search_chunks c WHERE {_GROUP} IN (SELECT value FROM json_each(?)) "  # noqa: S608 — constants only
                "AND c.sens <= ? GROUP BY key",
                [json_list(rest), visibility.ceiling],
            )
            out.update({as_str(r[0]): as_int(r[1]) for r in rows})
        return out
