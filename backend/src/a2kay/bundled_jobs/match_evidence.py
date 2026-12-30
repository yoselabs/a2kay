from __future__ import annotations

import random
import time
from dataclasses import dataclass
from typing import TYPE_CHECKING

from pydantic import TypeAdapter

from a2kay.core.error_root import A2KayError

if TYPE_CHECKING:
    from collections.abc import Iterator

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

_EXCLUDED_LINKS = frozenset({"contained_in", "about", "derived_from", "evidence", "counter_evidence", "rejected_evidence"})
_MAX_ASKS = 5
_MAX_OPEN = 25
_SWEEP_SECONDS = 120.0
_PAGE = 500


@dataclass(frozen=True)
class _Assessment:
    uri: str
    title: str


def _get(obj: object, key: str) -> object:
    return obj.get(key) if isinstance(obj, dict) else getattr(obj, key, None)


def _get_text(obj: object, key: str) -> str | None:
    value = _get(obj, key)
    return value if isinstance(value, str) else None


_URI = "kay://entity/"
_PAYLOAD = TypeAdapter(dict[str, object])
_ITEMS = TypeAdapter(list[object])
_ROWS = TypeAdapter(list[dict[str, object]])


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


def read_entity(ctx: JobCtx, uri: str) -> EntityRead | None:
    try:
        return ctx.read(ref=uri.removeprefix(_URI), section="*")
    except A2KayError:
        return None


def _strength(entity: EntityRead) -> str | None:
    authored = entity.fields.get("strength")
    return str(authored) if authored else _DEFAULT_STRENGTH.get(entity.type)


def is_document(entity: EntityRead) -> bool:
    return _strength(entity) is not None or bool(entity.meta.attachments)


def _link(entity: EntityRead) -> str:
    title = entity.title
    anchor = f"{entity.type}/{entity.id}"
    return f"[[{anchor}|{title}]]" if title else f"[[{anchor}]]"


def _uri(entity: EntityRead) -> str:
    return f"kay://entity/{entity.type}/{entity.id}"


def open_assessments(ctx: JobCtx) -> dict[str, _Assessment]:
    assessments: dict[str, _Assessment] = {}
    for summary in _all(ctx, ASSESSMENT):
        uri = _row_uri(summary.ref)
        assessment = read_entity(ctx, uri)
        if assessment is None or str(assessment.fields.get("status") or "open") not in _OPEN_STATUSES:
            continue
        assessments[uri] = _Assessment(uri=uri, title=assessment.title or "")
    strengths: dict[str, str | None] = {}
    for edge in _edges(ctx, "evidence"):
        target = edge.target_uri
        if target is None or edge.source_uri not in assessments:
            continue
        if target not in strengths:
            entity = read_entity(ctx, target)
            strengths[target] = _strength(entity) if entity is not None else None
        if strengths[target] in _BACKING:
            assessments.pop(edge.source_uri, None)
    return assessments


def answered_pairs(ctx: JobCtx) -> set[tuple[str, str]]:
    return {(e.source_uri, e.target_uri) for field in _FIELD_FOR.values() for e in _edges(ctx, field) if e.target_uri}


def _my_asks(ctx: JobCtx) -> list[EntityRead]:
    found: list[EntityRead] = []
    for summary in ctx.graph.query(type_="ask", where={"asked_by": ASKER}, limit=10_000).items:
        ask = read_entity(ctx, _row_uri(summary.ref))
        if ask is not None:
            found.append(ask)
    return found


def _apply(ctx: JobCtx, ask: EntityRead) -> None:
    raw = ask.fields.get("payload")
    payload: dict[str, object] = _PAYLOAD.validate_python(raw) if isinstance(raw, dict) else {}
    field = _FIELD_FOR.get(str(ask.fields.get("answer")))
    assessment = read_entity(ctx, str(payload.get("assessment", ""))) if payload.get("assessment") else None
    if assessment is not None and field is not None:
        ctx.update(ref=assessment.ref, version=assessment.meta.version, add={field: [str(payload.get("link"))]})
    ctx.delete(ref=ask.ref)


def _apply_answers(ctx: JobCtx, asks: list[EntityRead]) -> int:
    answered = [a for a in asks if a.fields.get("answer")]
    for ask in answered:
        _apply(ctx, ask)
    return len(answered)


def _ask(ctx: JobCtx, document: EntityRead, assessment: _Assessment) -> None:
    title = document.title or document.id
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
            "The document or assessment links directly to the other. Does the document support or contradict this claim? "
            "`supports` adds it to the assessment's evidence, "
            "`contradicts` to its counter-evidence; `unrelated` records that it does not bear on it.\n"
        ),
    )


def _changed(args: object) -> list[str]:
    many = args.get("node_uris") if isinstance(args, dict) else None
    return [str(u) for u in _ITEMS.validate_python(many) if u] if isinstance(many, list) else []


def _asked(asks: list[EntityRead]) -> set[tuple[str, str]]:
    pairs: set[tuple[str, str]] = set()
    for ask in asks:
        raw = ask.fields.get("payload")
        if ask.fields.get("answer") or not isinstance(raw, dict):
            continue
        payload = raw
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
    started = time.monotonic()
    skip = answered_pairs(ctx) | _asked(asks)
    pairs = _pairs(ctx, changed, started)
    asked = 0
    per_document: dict[str, int] = {}
    for assessment, uri in pairs:
        if asked >= _MAX_OPEN - still_open or time.monotonic() - started > _SWEEP_SECONDS:
            break
        if (assessment, uri) in skip or per_document.get(uri, 0) >= _MAX_ASKS:
            continue
        held = _eligible(ctx, assessment)
        if held is None:
            continue
        document = read_entity(ctx, uri)
        if document is None or not is_document(document):
            continue
        _ask(ctx, document, _Assessment(assessment, held.title or ""))
        skip.add((assessment, uri))
        per_document[uri] = per_document.get(uri, 0) + 1
        asked += 1
        if asked >= _MAX_OPEN - still_open:
            break
    return {"mode": "reactive" if changed else "sweep", "applied": applied, "asked": asked}


def _eligible(ctx: JobCtx, uri: str) -> EntityRead | None:
    held = read_entity(ctx, uri)
    if held is None or str(held.fields.get("status") or "open") not in _OPEN_STATUSES:
        return None
    evidence = held.fields.get("evidence")
    for item in _ROWS.validate_python(evidence or []):
        target = read_entity(ctx, _URI + str(item["ref"]))
        if target is not None and _strength(target) in _BACKING:
            return None
    return held


def _pairs(ctx: JobCtx, changed: list[str], started: float) -> Iterator[tuple[str, str]]:
    nodes = (
        list(dict.fromkeys(changed))
        if changed
        else [_row_uri(row.ref) for row in _all(ctx, ASSESSMENT) if (row.status or "open") in _OPEN_STATUSES]
    )
    if not changed:
        random.shuffle(nodes)
    for node in nodes:
        if time.monotonic() - started > _SWEEP_SECONDS:
            return
        for linked in direct_links(ctx, node):
            if node.startswith(_URI + ASSESSMENT + "/"):
                yield node, linked
            elif linked.startswith(_URI + ASSESSMENT + "/"):
                yield linked, node


def direct_links(ctx: JobCtx, uri: str) -> set[str]:
    type_, id_ = _type_id(uri)
    walked = ctx.graph.walk(type_=type_, id_=id_, steps=1)
    raw = _get(walked, "edges")
    edges: list[object] = raw if isinstance(raw, list) else []
    linked: set[str] = set()
    for edge in edges:
        if _get_text(edge, "edge_type") in _EXCLUDED_LINKS:
            continue
        source, target = _get_text(edge, "source_uri"), _get_text(edge, "target_uri")
        other = target if source == uri else source if target == uri else None
        if other and other != uri:
            linked.add(other)
    return linked
