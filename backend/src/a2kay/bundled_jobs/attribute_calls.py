from __future__ import annotations

import time
from datetime import UTC, datetime
from typing import TYPE_CHECKING, cast

from pydantic import TypeAdapter

from a2kay.core.typed_errors import A2KayError
from a2kay.services.jobs.answers.notes import REFUSED_ANSWER, note_unapplied_answer
from a2kay.services.jobs.call_candidates import known_targets, paged, score_call
from a2kay.services.jobs.failure_asks import ensure_failure_ask, failure_asks, resolve_failure_asks

if TYPE_CHECKING:
    from a2kay.core.calls.call_attribution import Known
    from a2kay.core.calls.call_evidence import Evidence
    from a2kay.jobsdk import JobCtx
    from a2kay.wire.models import EntityRead

__a2kay_job__ = {
    "name": "attribute-calls",
    "kinds": ["conversation", "ask"],
    "schedule": "30m",
    "triggers": ["conversation.created"],
    "timeout_seconds": 600,
}

ASKER = "attribute-calls"
_FIELD = {"project": "projects", "org": "companies", "person": "mentions"}
_STOP_AFTER_SECONDS = 420


def _row(evidence: Evidence, *, method: str, status: str, run: str) -> dict[str, object]:
    row: dict[str, object] = {"target": evidence.ref, "count": evidence.mentions, "method": method, "status": status, "run": run}
    if evidence.first_at is not None:
        row["first_at"] = evidence.first_at
    return row


def _ref_of(value: object) -> str:
    return str(cast("dict[str, object]", value)["ref"] if isinstance(value, dict) else value)


def _rows(held: EntityRead) -> list[dict[str, object]]:
    rows = cast("list[dict[str, object]]", held.fields.get("attributions") or [])
    return [{**row, "target": _ref_of(row["target"])} for row in rows]


def _linked(held: EntityRead) -> set[str]:
    return {_ref_of(link) for field in _FIELD.values() for link in cast("list[object]", held.fields.get(field) or [])}


def _attribute(ctx: JobCtx, ref: str, known: list[Known], run: str) -> tuple[str, dict[str, int]]:
    held = ctx.read(ref=ref, section="*")
    skip = _linked(held) | {str(r["target"]) for r in _rows(held)}
    scored = score_call(ctx, held, known, skip)
    strong = [e for e in scored if e.tier == "strong"]
    weak = [e for e in scored if e.tier == "weak"]
    rows = _rows(held)
    add: dict[str, list[str]] = {}
    for evidence in strong:
        rows.append(_row(evidence, method="title" if evidence.in_title else "mentions", status="auto", run=run))
        add.setdefault(_FIELD[evidence.ref.split("/", 1)[0]], []).append(evidence.ref)
    rows.extend(_row(e, method="mentions", status="proposed", run=run) for e in weak)
    fields: dict[str, object] = {"attribution": None}
    if rows:
        fields["attributions"] = rows
    ctx.update(ref=ref, version=held.meta.version, fields=fields, **({"add": add} if add else {}))
    return "attributed", {"linked": len(strong), "proposed": len(weak)}


def run(ctx: JobCtx, args: dict[str, object]) -> dict[str, object]:
    apply_answers(ctx)
    started = time.monotonic()
    given = args.get("stop_after_seconds", _STOP_AFTER_SECONDS)
    stop_after = given if isinstance(given, int | float) else _STOP_AFTER_SECONDS
    run_id = f"{ASKER}:{datetime.now(UTC).strftime('%Y%m%dT%H%M%SZ')}"
    refs = [row.ref for row in paged(ctx, type_="conversation", where={"attribution": "pending", "medium": "call"}, order="when")]
    known: list[Known] = known_targets(ctx) if refs else []
    prior = failure_asks(ctx, ASKER)
    totals = {"attributed": 0, "linked": 0, "proposed": 0, "failed": 0}
    for ref in refs:
        if time.monotonic() - started >= stop_after:
            break
        try:
            outcome, counts = _attribute(ctx, ref, known, run_id)
        except A2KayError as exc:
            ensure_failure_ask(ctx, ASKER, exc, ref=ref)
            totals["failed"] += 1
        else:
            totals[outcome] += 1
            totals["linked"] += counts["linked"]
            totals["proposed"] += counts["proposed"]
    if refs and not totals["failed"]:
        resolve_failure_asks(ctx, prior)
    return {**totals, "run": run_id}


_PAYLOAD = TypeAdapter(dict[str, object])
_ITEMS = TypeAdapter(list[object])
_ROWS = TypeAdapter(list[dict[str, object]])


def _ref(value: object) -> str:
    raw = value.get("ref", "") if isinstance(value, dict) else value
    return str(raw or "").removeprefix("kay://entity/").removeprefix("[[").removesuffix("]]").split("|", 1)[0].strip()


def apply_answer(ctx: JobCtx, payload: dict[str, object], answer: object) -> str | None:
    if answer not in {"yes", "no"}:
        return "unknown attribution answer"
    held = ctx.read(ref=_ref(payload.get("conversation")), section="*")
    target = _ref(payload.get("target"))
    kind = target.split("/", 1)[0]
    if kind not in _FIELD:
        return "the attribution target is missing or has an unknown kind"
    raw_rows = held.fields.get("attributions")
    rows = [{**r, "target": _ref(r["target"])} for r in _ROWS.validate_python(raw_rows or [])]
    if not any(r["target"] == target for r in rows):
        return "the proposed attribution row is missing"
    yes = answer == "yes"
    rows = [{**r, "status": "confirmed" if yes else "rejected"} if r["target"] == target else r for r in rows]
    field = _FIELD[kind]
    existing = held.fields.get(field)
    linked = {_ref(item) for item in _ITEMS.validate_python(existing)} if isinstance(existing, list) else set()
    add = {field: [target]} if yes and target not in linked else {}
    if yes:
        ctx.read(ref=target)
    ctx.update(ref=held.ref, version=held.meta.version, fields={"attributions": rows}, **({"add": add} if add else {}))
    return None


def old_asks(ctx: JobCtx) -> list[EntityRead]:
    return [ctx.read(ref=row.ref) for row in paged(ctx, type_="ask", where={"asked_by": "attribute-calls"})]


def apply_answers(ctx: JobCtx) -> None:
    for ask in old_asks(ctx):
        answer = ask.fields.get("answer")
        if not answer:
            continue
        try:
            reason = apply_answer(ctx, _PAYLOAD.validate_python(ask.fields.get("payload") or {}), answer)
            if reason is None:
                ctx.delete(ref=ask.ref, version=ask.meta.version)
            else:
                note_unapplied_answer(ctx, ask.ref, reason)
        except A2KayError:
            note_unapplied_answer(ctx, ask.ref, REFUSED_ANSWER)
