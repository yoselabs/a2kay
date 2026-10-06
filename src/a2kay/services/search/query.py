"""Tiered retrieval: name, text, related — one hit per entity (ADR 0023, 03-search §5).

A query is matched three ways, and each hit says which (``match``):

- ``name`` — the query IS the entity's ref, id, title or alias. Found by the caller
  (``Retrieval``, which holds the graph's ``node_key``) and handed in as ``named``.
- ``text`` — every word and every exact term (id, date, quoted phrase) occurs somewhere
  in the entity. Ranked by Reciprocal-Rank Fusion of BM25 and cosine over that set
  only, so the best-written match still comes first. Counted exactly: ``total``.
- ``related`` — semantic or partial-word matches, ranked by RRF of OR-BM25 and cosine.
  Never counted. By default it only answers a query that has no name or text hit; an
  identifier-only query never gets it and never loads the embedding model.

The dense half (cosine in the text order, the vector leg of ``related``) needs a query
vector and embedded chunks. Until the search-warm service has embedded any chunk it is
skipped: the text tier keeps its BM25 order and ``related`` is OR-BM25 alone.

``mode="lex"`` is a different question — "more like this", asked by the evidence
matcher with a whole document as the query — and keeps an any-word BM25 ranking with a
rank-derived score, one hit per entity.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING, Literal

from a2kay.services.search import embed
from a2kay.services.search.match import boundary_pattern, parse, word_start

if TYPE_CHECKING:
    from collections.abc import Callable, Collection, Sequence

    from a2kay.core.sensitivity import Visibility
    from a2kay.services.search.index import GroupMatch, SearchStore
    from a2kay.wire.models import SearchMode

_RRF_K = 60
#: Candidate chunks per leg for the related tier. The cosine leg is a full scan anyway.
_RELATED_POOL = 200
#: Most related entities a page may carry.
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
    #: Name + text entities matched, whatever ``limit`` kept; ``None`` for ``lex``.
    total: int | None


def _rrf(*rankings: list[tuple[int, float]], k: int = _RRF_K) -> list[tuple[int, float]]:
    fused: dict[int, float] = {}
    for ranking in rankings:
        for rank, (cid, _) in enumerate(ranking):
            fused[cid] = fused.get(cid, 0.0) + 1.0 / (k + rank + 1)
    return sorted(fused.items(), key=lambda x: -x[1])


#: The ATX heading lines a chunk opens with.
_LEADING_HEADINGS = re.compile(r"\A(?:[ \t]*#{1,6}[ \t][^\n]*\n+)+")


def _snippet(body: str, patterns: Sequence[str] = (), width: int = _SNIPPET) -> str:
    """``width`` characters of ``body`` around the first match of any pattern."""
    flat = " ".join(body.split())
    starts = [m.start() for p in patterns if (m := re.search(p, flat))]
    start = max(0, min(starts) - width // 4) if starts else 0
    return flat[start : start + width]


def _hit(store: SearchStore, cid: int, score: float, match: Match | None, hits: int | None, patterns: Sequence[str]) -> Hit | None:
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
    """A loose locator for a stemmed word in a snippet: its leading letters at a word start."""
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
    """Name hits, then text hits, then (per ``related``) the related tail; ``limit`` entities.

    ``query_vector`` is ``query`` already embedded — the verb computes it off the event
    loop when :func:`wants_vector` says so. Without it, a caller that needs one embeds
    here. ``entities`` keeps, of the keys it is given, those a hit may name: the text tier
    is cut to them before it is counted, so ``total`` never counts a hit the caller drops.
    """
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
        hit = _hit(store, m.best_cid, m.score, "text", m.hits, patterns)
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
    #: An id, date or quoted phrase only: it never embeds and never has a related tier.
    exact_only: bool
    #: One word and nothing else ("Fabrikam"): a lookup, whose matches are its answer — the
    #: related tier does not pad it once the word matched (find-fuzzy-tier).
    lookup: bool = False


def tiers(store: SearchStore, query: str, *, visibility: Visibility) -> Tiers:
    """Every entity (or non-entity file) ``visibility`` admits in which every word and exact
    term of ``query`` occurs."""
    parsed = parse(query)
    patterns = [boundary_pattern(t) for t in parsed.exact] + [_word_pattern(w) for w in parsed.words]
    return Tiers(
        text=store.matches(parsed.words, parsed.exact, visibility=visibility),
        patterns=patterns,
        exact_only=parsed.is_identifier or parsed.is_empty,
        lookup=len(parsed.words) == 1 and not parsed.exact,
    )


def fuse_text(store: SearchStore, text: list[GroupMatch], qemb: list[float] | None, *, visibility: Visibility) -> list[GroupMatch]:
    """The text tier in RRF order of its keyword and dense ranks; keyword order without a vector."""
    if qemb is None or len(text) < 2:
        return text
    return _fuse_text(store, text, qemb, visibility)


def related_keys(
    store: SearchStore, query: str, qemb: list[float] | None, *, exclude: set[str], n: int, visibility: Visibility
) -> list[tuple[str, int]]:
    """Up to ``n`` ``(key, best chunk)`` only similar to ``query``, best first."""
    legs = [store.lex(query, _RELATED_POOL, visibility=visibility)]
    if qemb is not None:
        legs.append(store.vec(qemb, _RELATED_POOL, visibility=visibility))
    fused = _rrf(*legs)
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
    """The window of chunk ``cid`` around the first matched term."""
    row = store.chunk(cid)
    return None if row is None else _snippet(row["body"], patterns)


def passage(store: SearchStore, cid: int, patterns: Sequence[str], *, width: int = _SNIPPET) -> tuple[str | None, str] | None:
    """Chunk ``cid`` as a passage: the section ``read`` opens on it, and its ``width``-char
    window around the match. The headings the chunk opens with are left out: the section
    names them, and the first is mostly the row's own title again."""
    row = store.chunk(cid)
    if row is None:
        return None
    body = str(row["body"])
    text = _LEADING_HEADINGS.sub("", body)
    return row["section"], _snippet(text if text.strip() else body, patterns, width)


def wants_vector(store: SearchStore, query: str, mode: SearchMode) -> bool:
    """Whether a ``query`` search needs it embedded: a hybrid word query over embedded chunks.

    An identifier, date or quoted-phrase query is matched whole and never embeds, and
    nothing is ranked against a vector while no chunk has one.
    """
    if mode != "hybrid":
        return False
    parsed = parse(query)
    return not (parsed.is_identifier or parsed.is_empty) and store.has_embeddings()


def _fuse_text(store: SearchStore, text: list[GroupMatch], qemb: list[float], visibility: Visibility) -> list[GroupMatch]:
    """The text tier, reordered by RRF of its BM25 rank and its cosine rank."""
    cos = store.cosine_by_key(qemb, [m.key for m in text], visibility=visibility)
    by_cos = sorted(text, key=lambda m: (-cos.get(m.key, 0.0), m.key))
    fused: dict[str, float] = {}
    for ranking in (text, by_cos):
        for rank, m in enumerate(ranking):
            fused[m.key] = fused.get(m.key, 0.0) + 1.0 / (_RRF_K + rank + 1)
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
    fused = _rrf(*legs)
    keys = store.keys_of([cid for cid, _ in fused])
    best: dict[str, tuple[int, float]] = {}
    for cid, score in fused:  # already best-first: the first chunk seen per key is its best
        key = keys.get(cid)
        if key is not None and key not in exclude and key not in best:
            best[key] = (cid, score)
    out: list[Hit] = []
    for cid, score in list(best.values())[:n]:
        hit = _hit(store, cid, score, "related", None, patterns)
        if hit is not None:
            out.append(hit)
    return out


def _similar(store: SearchStore, query: str, n: int, *, kinds: Collection[str] | None, visibility: Visibility) -> list[Hit]:
    """Any-word BM25, one hit per entity; ``score`` is ``1/(61+rank)``, the single-leg RRF it always was."""
    out: list[Hit] = []
    for rank, m in enumerate(store.lex_groups(query, n, kinds=kinds, visibility=visibility)):
        hit = _hit(store, m.best_cid, 1.0 / (_RRF_K + rank + 1), None, None, ())
        if hit is not None:
            out.append(hit)
    return out
