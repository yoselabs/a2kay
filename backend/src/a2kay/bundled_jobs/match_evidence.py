from __future__ import annotations

import random
import time
from dataclasses import dataclass
from typing import TYPE_CHECKING, cast

if TYPE_CHECKING:
    from a2kay.jobsdk import JobCtx
    from a2kay.wire.models import EdgeRow, EntityRead, EntityRow

__a2kay_job__: dict[str, object] = {
    "name": "match-evidence",
    "kinds": ["ask", "assessment"],
    "schedule": "30m",
    "triggers": ["*.created", "*.updated"],
    "timeout_seconds": 300,
}

ASKER = "match-evidence"
ASSESSMENT = "assessment"
SUPPORTS, CONTRADICTS, UNRELATED = "supports", "contradicts", "unrelated"
_FIELD_FOR = {SUPPORTS: "evidence", CONTRADICTS: "counter_evidence", UNRELATED: "rejected_evidence"}
_OPEN_STATUSES = frozenset({"open", "contested"})

_DEFAULT_STRENGTH = {"source": "reported", "doc": "documented", "conversation": "documented", "observation": "asserted"}
_BACKING = frozenset({"documented", "measured"})

_GRAPH_BASE = 100.0
_SELF_BONUS, _PARENT_BONUS, _OUTGOING_BONUS, _INCOMING_BONUS = 4.0, 3.0, 2.0, 1.0
_CONTAINED_IN = "contained_in"
_ABOUT = "about"

_SEARCH_ROWS = 25
_QUERY_CHARS = 4000
_MAX_ASKS = 5
_MAX_OPEN = 25
_SWEEP_SECONDS = 120.0
_PAGE = 500


@dataclass(frozen=True)
class _Assessment:
    uri: str
    title: str
    anchors: frozenset[str]


@dataclass(frozen=True)
class _Candidate:
    assessment: _Assessment
    score: float
    reason: str


def _get(obj: object, key: str) -> object:
    return obj.get(key) if isinstance(obj, dict) else getattr(obj, key, None)


def _get_text(obj: object, key: str) -> str | None:
    value = _get(obj, key)
    return value if isinstance(value, str) else None


_URI = "kay://entity/"


def _type_id(uri: str) -> tuple[str, str]:
    type_, id_ = uri.removeprefix(_URI).split("/", 1)
    return type_, id_


def _row_uri(ref: str) -> str:
    return f"{_URI}{ref}"


def _all(ctx: JobCtx, type_: str | None) -> list[EntityRow]:
    out: list[EntityRow] = []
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
    try:
        return ctx.read(ref=uri.removeprefix(_URI), section="*")
    except Exception:  # noqa: BLE001
        return None


def _strength(entity: EntityRead) -> str | None:
    authored = entity.fields.get("strength")
    return str(authored) if authored else _DEFAULT_STRENGTH.get(entity.type)


def _is_document(entity: EntityRead) -> bool:
    return _strength(entity) is not None or bool(entity.meta.attachments)


def _link(entity: EntityRead) -> str:
    title = entity.title
    anchor = f"{entity.type}/{entity.id}"
    return f"[[{anchor}|{title}]]" if title else f"[[{anchor}]]"


def _uri(entity: EntityRead) -> str:
    return f"kay://entity/{entity.type}/{entity.id}"


def _open_assessments(ctx: JobCtx) -> dict[str, _Assessment]:
    assessments: dict[str, _Assessment] = {}
    for summary in _all(ctx, ASSESSMENT):
        uri = _row_uri(summary.ref)
        assessment = _read(ctx, uri)
        if assessment is None or str(assessment.fields.get("status") or "open") not in _OPEN_STATUSES:
            continue
        assessments[uri] = _Assessment(uri=uri, title=assessment.title or "", anchors=frozenset({uri}))
    anchors: dict[str, set[str]] = {uri: {uri} for uri in assessments}
    for edge_type in (_CONTAINED_IN, _ABOUT):
        for edge in _edges(ctx, edge_type):
            if edge.source_uri in anchors and edge.target_uri:
                anchors[edge.source_uri].add(edge.target_uri)
    strengths: dict[str, str | None] = {}
    for edge in _edges(ctx, "evidence"):
        target = edge.target_uri
        if target is None or edge.source_uri not in assessments:
            continue
        if target not in strengths:
            entity = _read(ctx, target)
            strengths[target] = _strength(entity) if entity is not None else None
        if strengths[target] in _BACKING:
            assessments.pop(edge.source_uri, None)
    return {uri: _Assessment(uri=c.uri, title=c.title, anchors=frozenset(anchors[uri])) for uri, c in assessments.items()}


def _answered_pairs(ctx: JobCtx) -> set[tuple[str, str]]:
    return {(e.source_uri, e.target_uri) for field in _FIELD_FOR.values() for e in _edges(ctx, field) if e.target_uri}


def _my_asks(ctx: JobCtx) -> list[EntityRead]:
    found: list[EntityRead] = []
    for summary in ctx.graph.query(type_="ask", where={"asked_by": ASKER}, limit=10_000).items:
        ask = _read(ctx, _row_uri(summary.ref))
        if ask is not None:
            found.append(ask)
    return found


def _apply(ctx: JobCtx, ask: EntityRead) -> None:
    raw = ask.fields.get("payload")
    payload: dict[str, object] = cast("dict[str, object]", raw) if isinstance(raw, dict) else {}
    field = _FIELD_FOR.get(str(ask.fields.get("answer")))
    assessment = _read(ctx, str(payload.get("assessment", ""))) if payload.get("assessment") else None
    if assessment is not None and field is not None:
        ctx.update(ref=assessment.ref, version=assessment.meta.version, add={field: [str(payload.get("link"))]})
    ctx.delete(ref=ask.ref)


def _apply_answers(ctx: JobCtx, asks: list[EntityRead]) -> int:
    answered = [a for a in asks if a.fields.get("answer")]
    for ask in answered:
        _apply(ctx, ask)
    return len(answered)


def _related(ctx: JobCtx, document: EntityRead) -> dict[str, tuple[float, str]]:
    related: dict[str, tuple[float, str]] = {}
    me = _uri(document)

    def offer(uri: str | None, bonus: float, why: str) -> None:
        if uri and uri != me and (uri not in related or bonus > related[uri][0]):
            related[uri] = (bonus, why)

    walked = ctx.graph.walk(type_=document.type, id_=document.id, steps=1)
    edges = _get(walked, "edges")
    listed: list[object] = edges if isinstance(edges, list) else []
    for edge in listed:
        source, target, edge_type = _get_text(edge, "source_uri"), _get_text(edge, "target_uri"), _get_text(edge, "edge_type")
        if source == me:
            if edge_type == _CONTAINED_IN:
                offer(target, _PARENT_BONUS, "it sits in the same place as the assessment")
            else:
                offer(target, _OUTGOING_BONUS, "it links to the assessment or what the assessment is about")
        elif target == me:
            offer(source, _INCOMING_BONUS, "the assessment or what it is about links to it")
    return related


def _candidates(ctx: JobCtx, document: EntityRead, opens: dict[str, _Assessment]) -> list[_Candidate]:
    found: dict[str, _Candidate] = {}
    related = _related(ctx, document)
    for assessment in opens.values():
        near = [related[a] for a in assessment.anchors if a in related]
        if near:
            bonus, why = max(near)
            if assessment.uri in related:
                bonus, why = _SELF_BONUS, related[assessment.uri][1]
            found[assessment.uri] = _Candidate(assessment, _GRAPH_BASE + bonus, why)
    text = " ".join(filter(None, [document.title or "", document.body or ""])).strip()
    if document.body and document.body.strip():
        for hit in ctx.search(text[:_QUERY_CHARS], kinds=[ASSESSMENT], mode="lex", limit=_SEARCH_ROWS).items:
            assessment = opens.get(_row_uri(hit.ref))
            if assessment is not None and assessment.uri not in found:
                found[assessment.uri] = _Candidate(assessment, float(hit.score), "its text matches the assessment")
    return sorted(found.values(), key=lambda c: (-c.score, c.assessment.uri))


def _ask(ctx: JobCtx, document: EntityRead, candidate: _Candidate) -> None:
    title = document.title or document.id
    assessment = candidate.assessment
    assessment_type, assessment_id = _type_id(assessment.uri)
    ctx.create(
        type_="ask",
        title=f'Does "{title}" bear on "{assessment.title}"?',
        fields={
            "about": [_link(document), f"[[{assessment_type}/{assessment_id}]]"],
            "options": [SUPPORTS, CONTRADICTS, UNRELATED],
            "asked_by": ASKER,
            "payload": {"assessment": assessment.uri, "document": _uri(document), "link": _link(document)},
        },
        body=(
            f"Proposed because {candidate.reason}. `supports` adds it to the assessment's evidence, "
            "`contradicts` to its counter-evidence; `unrelated` records that it does not bear on it.\n"
        ),
    )


def _match(ctx: JobCtx, uri: str, opens: dict[str, _Assessment], skip: set[tuple[str, str]], room: int) -> int:
    if room <= 0:
        return 0
    document = _read(ctx, uri)
    if document is None or not _is_document(document):
        return 0
    eligible = {c.uri: c for c in opens.values() if (c.uri, uri) not in skip and c.uri != uri}
    if not eligible:
        return 0
    chosen = _candidates(ctx, document, eligible)[: min(_MAX_ASKS, room)]
    for candidate in chosen:
        _ask(ctx, document, candidate)
        skip.add((candidate.assessment.uri, uri))
    return len(chosen)


def _changed(args: object) -> list[str]:
    many = cast("dict[str, object]", args).get("node_uris") if isinstance(args, dict) else None
    return [str(u) for u in cast("list[object]", many) if u] if isinstance(many, list) else []


def _asked(asks: list[EntityRead]) -> set[tuple[str, str]]:
    pairs: set[tuple[str, str]] = set()
    for ask in asks:
        raw = ask.fields.get("payload")
        if ask.fields.get("answer") or not isinstance(raw, dict):
            continue
        payload = cast("dict[str, object]", raw)
        pairs.add((str(payload.get("assessment")), str(payload.get("document"))))
    return pairs


def run(ctx: JobCtx, args: dict[str, object]) -> dict[str, object]:
    asks = _my_asks(ctx)
    applied = _apply_answers(ctx, asks)
    changed = _changed(args)
    still_open = sum(1 for a in asks if not a.fields.get("answer"))
    if still_open >= _MAX_OPEN:
        return {
            "mode": "reactive" if changed else "sweep",
            "applied": applied,
            "asked": 0,
            "reason": "waiting on the owner's answers",
        }
    opens = _open_assessments(ctx)
    skip = _answered_pairs(ctx) | _asked(asks)
    asked = 0
    if changed:
        for uri in changed:
            asked += _match(ctx, uri, opens, skip, _MAX_OPEN - still_open - asked)
        return {"mode": "reactive", "applied": applied, "asked": asked}
    documents = [_row_uri(s.ref) for s in _all(ctx, None) if not s.derived_from]
    random.shuffle(documents)
    started = time.monotonic()
    for uri in documents:
        room = _MAX_OPEN - still_open - asked
        if not opens or room <= 0 or time.monotonic() - started > _SWEEP_SECONDS:
            break
        asked += _match(ctx, uri, opens, skip, room)
    return {"mode": "sweep", "applied": applied, "asked": asked}
