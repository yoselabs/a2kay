from __future__ import annotations

import re
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING, Literal

from a2kay.services.search import embed
from a2kay.services.search.fuzzy import rrf, rrf_score
from a2kay.services.search.match import boundary_pattern, parse, word_start
from a2kay.services.search.stages import stage

if TYPE_CHECKING:
    from collections.abc import Callable, Collection, Sequence

    from a2kay.core.sensitivity import Visibility
    from a2kay.services.search.index import SearchStore
    from a2kay.services.search.index.reads import GroupMatch
    from a2kay.wire.models import SearchMode

_RELATED_POOL = 200
_RELATED_CAP = 50
_SNIPPET = 240

Match = Literal["name", "text", "related"]
RelatedPolicy = Literal["fallback", "after"]


@dataclass(frozen=True)
class Hit:
    node_uri: str | None
    type: str | None
    file: str
    line: int
    snippet: str
    score: float
    match: Match | None = None
    hits: int | None = None


@dataclass(frozen=True)
class Results:
    hits: list[Hit]
    total: int | None


_LEADING_HEADINGS = re.compile(r"\A(?:[ \t]*#{1,6}[ \t][^\n]*\n+)+")


def _snippet(body: str, patterns: Sequence[str] = (), width: int = _SNIPPET) -> str:
    flat = " ".join(body.split())
    starts = [m.start() for p in patterns if (m := re.search(p, flat))]
    start = max(0, min(starts) - width // 4) if starts else 0
    return flat[start : start + width]


def _hit(store: SearchStore, cid: int, score: float, match: Match | None, hits: int | None, *, patterns: Sequence[str]) -> Hit | None:
    row = store.chunk(cid)
    if row is None:
        return None
    return Hit(
        node_uri=row["node_uri"],
        type=row["type_"],
        file=row["file"],
        line=row["line"],
        snippet=_snippet(row["body"], patterns),
        score=round(score, 6),
        match=match,
        hits=hits,
    )


def _word_pattern(word: str) -> str:
    stem = word[: max(4, len(word) - 3)]
    return word_start(stem)


def search(
    store: SearchStore,
    query: str,
    limit: int = 8,
    *,
    kinds: Collection[str] | None = None,
    mode: SearchMode = "hybrid",
    named: Sequence[Hit] = (),
    related: RelatedPolicy = "fallback",
    query_vector: list[float] | None = None,
    entities: Callable[[Sequence[str]], Collection[str]] | None = None,
    visibility: Visibility,
) -> Results:
    if mode == "lex":
        return Results(hits=_similar(store, query, limit, kinds=kinds, visibility=visibility), total=None)

    parsed = parse(query)
    named = list(named)
    taken = {h.node_uri for h in named}
    patterns = [boundary_pattern(t) for t in parsed.exact] + [_word_pattern(w) for w in parsed.words]

    text = [m for m in store.matches(parsed.words, parsed.exact, kinds=kinds, visibility=visibility) if m.key not in taken]
    if entities is not None:
        kept = entities([m.key for m in text])
        text = [m for m in text if m.key in kept]
    qemb = query_vector
    if qemb is None and wants_vector(store, query, mode):
        qemb = embed.embed_query(query)
    text = fuse_text(store, text, qemb, visibility=visibility)

    hits = list(named[:limit])
    for m in text[: max(0, limit - len(hits))]:
        hit = _hit(store, m.best_cid, m.score, "text", m.hits, patterns=patterns)
        if hit is not None:
            hits.append(hit)

    room = limit - len(hits)
    wants_related = related == "after" or (not named and not text)
    if room > 0 and wants_related and not parsed.is_identifier and not parsed.is_empty:
        seen = taken | {m.key for m in text}
        hits.extend(
            _related(store, query, qemb, kinds=kinds, exclude=seen, n=min(room, _RELATED_CAP), patterns=patterns, visibility=visibility)
        )
    return Results(hits=hits, total=len(named) + len(text))


@dataclass(frozen=True)
class Tiers:
    """A text's ``text`` tier, unranked by the dense leg, and how to show and widen it.

    ``find`` (graph-index, vault-search) narrows these to the entities its filters
    admit before it ranks or counts them, which :func:`search` cannot: it cuts to
    ``limit`` first.
    """

    text: list[GroupMatch]
    patterns: list[str]
    exact_only: bool
    lookup: bool = False


def tiers(store: SearchStore, query: str, *, visibility: Visibility) -> Tiers:
    parsed = parse(query)
    patterns = [boundary_pattern(t) for t in parsed.exact] + [_word_pattern(w) for w in parsed.words]
    with stage("fts"):
        matched = store.matches(parsed.words, parsed.exact, visibility=visibility)
    return Tiers(
        text=matched,
        patterns=patterns,
        exact_only=parsed.is_identifier or parsed.is_empty,
        lookup=len(parsed.words) == 1 and not parsed.exact,
    )


def fuse_text(store: SearchStore, text: list[GroupMatch], qemb: list[float] | None, *, visibility: Visibility) -> list[GroupMatch]:
    if qemb is None or len(text) < 2:
        return text
    return _fuse_text(store, text, qemb, visibility)


def related_keys(
    store: SearchStore, query: str, qemb: list[float] | None, *, exclude: set[str], n: int, visibility: Visibility
) -> list[tuple[str, int]]:
    legs = [store.lex(query, _RELATED_POOL, visibility=visibility)]
    if qemb is not None:
        legs.append(store.vec(qemb, _RELATED_POOL, visibility=visibility))
    fused = rrf([([cid for cid, _ in leg], 1.0) for leg in legs])
    keys = store.keys_of([cid for cid, _ in fused])
    best: dict[str, int] = {}
    for cid, _score in fused:
        key = keys.get(cid)
        if key is not None and key not in exclude and key not in best:
            best[key] = cid
            if len(best) >= n:
                break
    return list(best.items())


def snippet(store: SearchStore, cid: int, patterns: Sequence[str]) -> str | None:
    row = store.chunk(cid)
    return None if row is None else _snippet(row["body"], patterns)


def passage(store: SearchStore, cid: int, patterns: Sequence[str], *, width: int = _SNIPPET) -> tuple[str | None, str, str | None] | None:
    row = store.chunk(cid)
    if row is None:
        return None
    body = row["body"]
    text = _LEADING_HEADINGS.sub("", body)
    return row["section"], _snippet(text if text.strip() else body, patterns, width), row["attachment"]


def wants_vector(store: SearchStore, query: str, mode: SearchMode) -> bool:
    if mode != "hybrid":
        return False
    parsed = parse(query)
    return not (parsed.is_identifier or parsed.is_empty) and store.has_embeddings()


def _fuse_text(store: SearchStore, text: list[GroupMatch], qemb: list[float], visibility: Visibility) -> list[GroupMatch]:
    with stage("vector"):
        cos = store.cosine_by_key(qemb, [m.key for m in text], visibility=visibility)
    by_cos = sorted(text, key=lambda m: (-cos.get(m.key, 0.0), m.key))
    fused = dict(rrf([([m.key for m in ranking], 1.0) for ranking in (text, by_cos)]))
    return [replace(m, score=fused[m.key]) for m in sorted(text, key=lambda m: (-fused[m.key], m.key))]


def _related(
    store: SearchStore,
    query: str,
    qemb: list[float] | None,
    *,
    kinds: Collection[str] | None,
    exclude: set[str | None],
    n: int,
    patterns: Sequence[str],
    visibility: Visibility,
) -> list[Hit]:
    legs = [store.lex(query, _RELATED_POOL, kinds=kinds, visibility=visibility)]
    if qemb is not None:
        legs.append(store.vec(qemb, _RELATED_POOL, kinds=kinds, visibility=visibility))
    fused = rrf([([cid for cid, _ in leg], 1.0) for leg in legs])
    keys = store.keys_of([cid for cid, _ in fused])
    best: dict[str, tuple[int, float]] = {}
    for cid, score in fused:
        key = keys.get(cid)
        if key is not None and key not in exclude and key not in best:
            best[key] = (cid, score)
    out: list[Hit] = []
    for cid, score in list(best.values())[:n]:
        hit = _hit(store, cid, score, "related", None, patterns=patterns)
        if hit is not None:
            out.append(hit)
    return out


def _similar(store: SearchStore, query: str, n: int, *, kinds: Collection[str] | None, visibility: Visibility) -> list[Hit]:
    out: list[Hit] = []
    for rank, m in enumerate(store.lex_groups(query, n, kinds=kinds, visibility=visibility)):
        hit = _hit(store, m.best_cid, rrf_score(rank), None, None, patterns=())
        if hit is not None:
            out.append(hit)
    return out
