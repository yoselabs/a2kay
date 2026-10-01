"""match-evidence — asks the owner whether a document backs a claim (evidence-verification).

A statement stays unbacked until someone links the document that proves it, and nobody
remembers to. This job notices when a document arrives that might be that proof and
asks the owner, one ask per (statement, document) pair: accept or reject.

**What it matches.** A document is an entity of a kind with an evidence ``strength``
default (``source``, ``artifact``), one with an authored ``strength``, or one carrying an
attachment. A claim is an **open** statement: none of its ``evidence`` reaches a
document stronger than ``asserted``. Two passes, unioned, ranked, capped:

* **graph-local** — statements on the document's parent, on entities it links to, and
  on entities that link to it. Reads no text, so it works before a projection has
  filled the body.
* **search-widened** — the document's text, searched over statement text only
  (``ctx.search(kinds=["statement"], mode="lex")``). What catches a contract dropped in
  linked to nothing.

A graph hit always outranks a search hit: structure is a stronger signal than word
overlap.

**What it never does.** It never writes ``evidence`` on its own. Only the owner's
``accept`` does, applied on the next run with a keyed update of that one statement; a
``reject`` goes to ``rejected_evidence``, so the pair is never asked again. Then the ask
is deleted.

**How much it asks.** At most 25 of its asks are open at once; it asks more as the owner
answers.

**When it runs.** On every create and update (the scheduler hands it the changed
entities, coalesced), skipping anything that is not a document; and on a schedule, which
applies answers and sweeps documents in random order within a time budget, for an event
that never arrived or a body a projection filled in later.
"""

from __future__ import annotations

import random
import time
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, cast

from a2kay.core.slug import slugify

if TYPE_CHECKING:
    from a2kay.jobsdk import JobCtx
    from a2kay.wire.models import EdgeRow, EntityRead, EntitySummary

__a2kay_job__: dict[str, Any] = {
    "name": "match-evidence",
    "kinds": ["ask"],
    "schedule": "30m",
    "triggers": ["*.created", "*.updated"],
    "timeout_seconds": 300,
}

ASKER = "match-evidence"
STATEMENT = "statement"
EVIDENCE = "evidence"
REJECTED = "rejected_evidence"
ACCEPT, REJECT = "accept", "reject"

#: The strength a kind's documents have when they do not say (the kinds' own defaults).
_DEFAULT_STRENGTH = {"source": "corroborated", "artifact": "documented"}
#: Strengths that back a claim; ``asserted`` is a claim with nothing behind it.
_BACKING = frozenset({"corroborated", "documented"})

# Graph hits start here so they sort above any BM25 score: structure beats overlap.
_GRAPH_BASE = 100.0
_PARENT_BONUS, _OUTGOING_BONUS, _INCOMING_BONUS = 3.0, 2.0, 1.0
_CONTAINED_IN = "contained_in"

_SEARCH_ROWS = 25
# The document is the query; a long one adds cost, not signal.
_QUERY_CHARS = 4000
# Asks per document, so one broadly worded file cannot flood the owner.
_MAX_ASKS = 5
# Open asks at once. On kay-vault the first sweep found 845 pairs over 169 documents —
# 845 files and 845 commits for a queue nobody drains. The job asks more as the owner
# answers.
_MAX_OPEN = 25
# How long a scheduled sweep may spend on documents.
_SWEEP_SECONDS = 120.0
_PAGE = 500


@dataclass(frozen=True)
class _Statement:
    uri: str
    owner: str
    content: str


@dataclass(frozen=True)
class _Candidate:
    statement: _Statement
    score: float
    reason: str


def _get(obj: Any, key: str) -> Any:
    """A field of a router model (direct ctx) or of its decoded dict (loopback ctx)."""
    return obj.get(key) if isinstance(obj, dict) else getattr(obj, key, None)


def _type_id(uri: str) -> tuple[str, str]:
    type_, id_ = uri.removeprefix("kay://entity/").split("/", 1)
    return type_, id_


def _all(ctx: JobCtx, type_: str | None) -> list[EntitySummary]:
    out: list[EntitySummary] = []
    cursor: str | None = None
    while True:
        page = ctx.graph.query(type_=type_, limit=_PAGE, cursor=cursor)
        out.extend(page.items)
        cursor = page.next_cursor
        if not cursor:
            return out


def _edges(ctx: JobCtx, edge_type: str) -> list[EdgeRow]:
    out: list[EdgeRow] = []
    cursor: str | None = None
    while True:
        page = ctx.graph.edges(edge_type=edge_type, limit=_PAGE, cursor=cursor)
        out.extend(page.items)
        cursor = page.next_cursor
        if not cursor:
            return out


def _read(ctx: JobCtx, uri: str) -> EntityRead | None:
    """The entity at ``uri``, or ``None`` when it is gone (an event can outlive its entity)."""
    try:
        return ctx.read(type_=_type_id(uri)[0], id_=_type_id(uri)[1])
    except Exception:  # noqa: BLE001 — not-found arrives as a typed error direct, a spoke error over loopback
        return None


def _strength(entity: EntityRead) -> str | None:
    authored = entity.frontmatter.get("strength")
    return str(authored) if authored else _DEFAULT_STRENGTH.get(entity.type)


def _is_document(entity: EntityRead) -> bool:
    return _strength(entity) is not None or bool(entity.frontmatter.get("attachments"))


def _link(entity: EntityRead) -> str:
    title = entity.frontmatter.get("title")
    anchor = f"{entity.type}/{entity.id}"
    return f"[[{anchor}|{title}]]" if title else f"[[{anchor}]]"


# --- what is open, rejected, asked ----------------------------------------------


def _open_statements(ctx: JobCtx) -> dict[str, _Statement]:
    statements = {s.uri: _Statement(uri=s.uri, owner=s.derived_from, content=s.title or "") for s in _all(ctx, STATEMENT) if s.derived_from}
    strengths: dict[str, str | None] = {}
    for edge in _edges(ctx, EVIDENCE):
        target = edge.target_uri
        if target is None or edge.source_uri not in statements:
            continue
        if target not in strengths:
            entity = _read(ctx, target)
            strengths[target] = _strength(entity) if entity is not None else None
        if strengths[target] in _BACKING:
            statements.pop(edge.source_uri, None)
    return statements


def _rejected(ctx: JobCtx) -> set[tuple[str, str]]:
    return {(e.source_uri, e.target_uri) for e in _edges(ctx, REJECTED) if e.target_uri}


def _my_asks(ctx: JobCtx) -> list[EntityRead]:
    found: list[EntityRead] = []
    for summary in ctx.graph.query(type_="ask", where={"asked_by": ASKER}, limit=10_000).items:
        ask = _read(ctx, summary.uri)
        if ask is not None:
            found.append(ask)
    return found


# --- applying answers ---------------------------------------------------------


def _apply(ctx: JobCtx, ask: EntityRead) -> None:
    raw = ask.frontmatter.get("payload")
    payload: dict[str, Any] = cast("dict[str, Any]", raw) if isinstance(raw, dict) else {}
    answer = ask.frontmatter.get("answer")
    owner = _read(ctx, str(payload.get("owner", ""))) if payload.get("owner") else None
    if owner is not None and answer in (ACCEPT, REJECT):
        field = EVIDENCE if answer == ACCEPT else REJECTED
        for name, value in owner.frontmatter.items():
            if not isinstance(value, list):
                continue
            items = [cast("dict[str, Any]", i) for i in cast("list[object]", value) if isinstance(i, dict)]
            item = next((i for i in items if i.get("content") == payload.get("content")), None)
            if item is None:
                continue
            existing = list(item.get(field) or [])
            link = str(payload.get("link"))
            if link not in existing:
                sent: dict[str, Any] = {"content": item["content"], field: [*existing, link]}
                if item.get("id") is not None:
                    sent["id"] = item["id"]
                ctx.update(type_=owner.type, id_=owner.id, version=owner.version, frontmatter={name: [sent]})
            break
    ctx.delete(type_="ask", id_=ask.id)


def _apply_answers(ctx: JobCtx, asks: list[EntityRead]) -> int:
    answered = [a for a in asks if a.frontmatter.get("answer")]
    for ask in answered:
        _apply(ctx, ask)
    return len(answered)


# --- matching -------------------------------------------------------------------


def _related(ctx: JobCtx, document: EntityRead) -> dict[str, tuple[float, str]]:
    """Entities structurally near the document → (bonus, why), the strongest kept."""
    related: dict[str, tuple[float, str]] = {}
    me = f"kay://entity/{document.type}/{document.id}"

    def offer(uri: str | None, bonus: float, why: str) -> None:
        if uri and uri != me and (uri not in related or bonus > related[uri][0]):
            related[uri] = (bonus, why)

    walked = ctx.graph.walk(type_=document.type, id_=document.id, steps=1)
    for edge in _get(walked, "edges") or []:
        source, target, edge_type = _get(edge, "source_uri"), _get(edge, "target_uri"), _get(edge, "edge_type")
        if source == me:
            if edge_type == _CONTAINED_IN:
                offer(target, _PARENT_BONUS, "it sits inside the claim's entity")
            else:
                offer(target, _OUTGOING_BONUS, "it links to the claim's entity")
        elif target == me:
            offer(source, _INCOMING_BONUS, "the claim's entity links to it")
    return related


def _candidates(ctx: JobCtx, document: EntityRead, opens: dict[str, _Statement]) -> list[_Candidate]:
    found: dict[str, _Candidate] = {}
    related = _related(ctx, document)
    for stmt in opens.values():
        if stmt.owner in related:
            bonus, why = related[stmt.owner]
            found[stmt.uri] = _Candidate(stmt, _GRAPH_BASE + bonus, why)
    text = " ".join(filter(None, [str(document.frontmatter.get("title") or ""), document.body or ""])).strip()
    if document.body and document.body.strip():
        for hit in ctx.search(text[:_QUERY_CHARS], kinds=[STATEMENT], mode="lex", limit=_SEARCH_ROWS).items:
            stmt = opens.get(hit.node_uri or "")
            if stmt is not None and stmt.uri not in found:
                found[stmt.uri] = _Candidate(stmt, float(hit.score), "its text matches the claim")
    return sorted(found.values(), key=lambda c: (-c.score, c.statement.uri))


def _ask(ctx: JobCtx, document: EntityRead, candidate: _Candidate) -> None:
    title = document.frontmatter.get("title") or document.id
    stmt = candidate.statement
    owner_type, owner_id = _type_id(stmt.owner)
    ctx.create(
        type_="ask",
        slug=slugify(f"does {title} back it", fallback="evidence"),
        frontmatter={
            "title": f'Does "{title}" back "{stmt.content}"?',
            "about": [_link(document), f"[[{owner_type}/{owner_id}]]"],
            "options": [ACCEPT, REJECT],
            "asked_by": ASKER,
            "payload": {
                "owner": stmt.owner,
                "content": stmt.content,
                "statement": stmt.uri,
                "document": _uri(document),
                "link": _link(document),
            },
        },
        body=f"Proposed because {candidate.reason}. `accept` adds it to the claim's evidence; `reject` records that it does not back it.\n",
    )


def _uri(entity: EntityRead) -> str:
    return f"kay://entity/{entity.type}/{entity.id}"


def _match(ctx: JobCtx, uri: str, opens: dict[str, _Statement], skip: set[tuple[str, str]], room: int) -> int:
    if room <= 0:
        return 0
    document = _read(ctx, uri)
    if document is None or not _is_document(document):
        return 0
    eligible = {s.uri: s for s in opens.values() if (s.uri, uri) not in skip and s.owner != uri}
    if not eligible:
        return 0
    chosen = _candidates(ctx, document, eligible)[: min(_MAX_ASKS, room)]
    for candidate in chosen:
        _ask(ctx, document, candidate)
        skip.add((candidate.statement.uri, uri))
    return len(chosen)


def _changed(args: object) -> list[str]:
    """The changed entities a triggered run was handed (`node_uris`; `node_uri` is the older spelling)."""
    if not isinstance(args, dict):
        return []
    fields = cast("dict[str, object]", args)
    many = fields.get("node_uris")
    if isinstance(many, list):
        return [str(u) for u in cast("list[object]", many) if u]
    one = fields.get("node_uri")
    return [str(one)] if one else []


def _asked(asks: list[EntityRead]) -> set[tuple[str, str]]:
    """The (statement, document) pairs an open ask already proposes."""
    pairs: set[tuple[str, str]] = set()
    for ask in asks:
        raw = ask.frontmatter.get("payload")
        if ask.frontmatter.get("answer") or not isinstance(raw, dict):
            continue
        payload = cast("dict[str, Any]", raw)
        pairs.add((str(payload.get("statement")), str(payload.get("document"))))
    return pairs


def run(ctx: JobCtx, args: dict[str, Any]) -> dict[str, Any]:
    asks = _my_asks(ctx)
    applied = _apply_answers(ctx, asks)
    opens = _open_statements(ctx)
    skip = _rejected(ctx) | _asked(asks)
    changed = _changed(args)
    still_open = sum(1 for a in asks if not a.frontmatter.get("answer"))
    asked = 0
    if changed:
        for uri in changed:
            asked += _match(ctx, uri, opens, skip, _MAX_OPEN - still_open - asked)
        return {"mode": "reactive", "applied": applied, "asked": asked}
    documents = [s.uri for s in _all(ctx, None) if not s.derived_from]
    random.shuffle(documents)
    started = time.monotonic()
    for uri in documents:
        room = _MAX_OPEN - still_open - asked
        if not opens or room <= 0 or time.monotonic() - started > _SWEEP_SECONDS:
            break
        asked += _match(ctx, uri, opens, skip, room)
    return {"mode": "sweep", "applied": applied, "asked": asked}
