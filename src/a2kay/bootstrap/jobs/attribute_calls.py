"""Link each imported call to the projects, companies and people it is about, with the evidence (a2kay-cc0s.5).

No model. For every call marked ``attribution: pending`` the job finds candidates (``core.call_attribution``: the
calendar title, the opening minutes, the vault's hybrid search) and scores each by what the call says
(``core.call_evidence``):

- **strong** (the title names it, or three mentions in two turns): the link is written to ``projects`` (a project),
  ``companies`` (a company) or ``mentions`` (a person), with an ``attributions`` row, status ``auto``.
- **weak** (named once or twice): no link. A row with status ``proposed`` and an ask for the owner (``yes`` / ``no``).
- **none**: nothing.

The next run applies the answers first: ``yes`` links the target and makes the row ``confirmed``; ``no`` makes it
``rejected``. A target that already has a row, in any status, or is already linked is never touched again, so a
rerun changes nothing and a rejected link is never proposed twice. Every row carries the run id.

A call that has no room for its asks (``_MAX_OPEN_ASKS`` open at once) stays pending for a later run.
"""

from __future__ import annotations

import time
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any, cast

from a2kay.core.call_attribution import KINDS, Known, candidates
from a2kay.core.call_evidence import Evidence, Turn, parse_turns, score
from a2kay.core.typed_errors import A2KayError
from a2kay.services.jobs.failure_asks import ensure_failure_ask, failure_asks, resolve_failure_asks

if TYPE_CHECKING:
    from a2kay.jobsdk import JobCtx
    from a2kay.wire.models import EntityRead, EntityRow

__a2kay_job__ = {
    "name": "attribute-calls",
    "kinds": ["conversation", "ask"],
    "schedule": "30m",
    "triggers": ["conversation.created"],
    "timeout_seconds": 600,
}

ASKER = "attribute-calls"
YES, NO = "yes", "no"
#: The conversation field each kind of target is linked in.
_FIELD = {"project": "projects", "org": "companies", "person": "mentions"}
_PAGE = 200
_MAX_OPEN_ASKS = 25
_SEARCH_CHARS = 500
_STOP_AFTER_SECONDS = 420


def _paged(ctx: JobCtx, **query: Any) -> list[EntityRow]:
    rows: list[EntityRow] = []
    cursor: str | None = None
    while True:
        page = ctx.graph.query(limit=_PAGE, cursor=cursor, **query)
        rows.extend(page.items)
        cursor = page.next_cursor
        if not cursor:
            return rows


def _known(ctx: JobCtx) -> list[Known]:
    found: list[Known] = []
    for kind in KINDS:
        for row in _paged(ctx, type_=kind, fields=["aliases"]):
            aliases: Any = (row.fields or {}).get("aliases") or ()
            found.append(Known(row.ref, row.title or row.ref.split("/", 1)[1], aliases if isinstance(aliases, str) else tuple(aliases)))
    return found


def _turns(ctx: JobCtx, held: EntityRead) -> list[Turn]:
    transcripts = [a for a in held.meta.attachments if a.role == "transcript"]
    if not transcripts:
        return []
    data = ctx.attachment(ref=held.ref, name=transcripts[-1].name).bytes
    return parse_turns(data.decode("utf-8", errors="replace")) if data else []


def _search(ctx: JobCtx, per_kind: int) -> Any:
    def search(text: str, kind: str) -> list[str]:
        return [hit.ref for hit in ctx.search(text[:_SEARCH_CHARS], kinds=[kind], limit=per_kind).items]

    return search


def _row(evidence: Evidence, *, method: str, status: str, run: str) -> dict[str, Any]:
    row: dict[str, Any] = {"target": evidence.ref, "count": evidence.mentions, "method": method, "status": status, "run": run}
    if evidence.first_at is not None:
        row["first_at"] = evidence.first_at
    return row


def _ref_of(value: Any) -> str:
    """The ref of a link as a read gives it (``{"ref", "title"}``) or as a write takes it (the ref itself)."""
    return str(cast("dict[str, Any]", value)["ref"] if isinstance(value, dict) else value)


def _rows(held: EntityRead) -> list[dict[str, Any]]:
    """The conversation's ``attributions`` as plain rows whose ``target`` is a ref, ready to be written back."""
    rows = cast("list[dict[str, Any]]", held.fields.get("attributions") or [])
    return [{**row, "target": _ref_of(row["target"])} for row in rows]


def _linked(held: EntityRead) -> set[str]:
    return {_ref_of(link) for field in _FIELD.values() for link in held.fields.get(field) or []}


def _my_asks(ctx: JobCtx) -> list[EntityRead]:
    return [ctx.read(ref=row.ref) for row in _paged(ctx, type_="ask", where={"asked_by": ASKER})]


def _apply_answers(ctx: JobCtx, asks: list[EntityRead]) -> int:
    """Settle every answered ask: ``yes`` links and confirms, ``no`` rejects; then the ask is deleted."""
    answered = [a for a in asks if a.fields.get("answer")]
    for ask in answered:
        payload: dict[str, Any] = ask.fields.get("payload") or {}
        ref, target = str(payload.get("conversation", "")), str(payload.get("target", ""))
        try:
            held = ctx.read(ref=ref, section="*")
        except A2KayError:
            held = None
        if held is not None and target:
            yes: bool = ask.fields["answer"] == YES
            rows = [{**r, "status": ("confirmed" if yes else "rejected")} if r["target"] == target else r for r in _rows(held)]
            add: dict[str, list[str]] = {} if not yes or target in _linked(held) else {_FIELD[target.split("/", 1)[0]]: [target]}
            ctx.update(ref=ref, version=held.meta.version, fields={"attributions": rows}, **({"add": add} if add else {}))
        ctx.delete(ref=ask.ref)
    return len(answered)


def _ask(ctx: JobCtx, held: EntityRead, evidence: Evidence, title: str) -> None:
    call = held.title or held.id
    ctx.create(
        type_="ask",
        title=f"Is {call} about {title}?",
        fields={
            "about": [held.ref, evidence.ref],
            "options": [YES, NO],
            "asked_by": ASKER,
            "payload": {"conversation": held.ref, "target": evidence.ref},
        },
        body=(
            f"Proposed because the call names it {evidence.mentions} time(s) in {evidence.segments} turn(s), "
            "too little to link without you. `yes` links it, `no` is remembered so it is not proposed again.\n"
        ),
    )


def _attribute(ctx: JobCtx, ref: str, known: list[Known], run: str, room: int) -> tuple[str, dict[str, int]]:
    """One call's outcome (``attributed`` or ``deferred``) and its counts of links written and asks filed."""
    held = ctx.read(ref=ref, section="*")
    turns = _turns(ctx, held)
    event_title = held.fields.get("event_title")
    opening = " ".join(turn.text for turn in turns)
    titles = {k.ref: k.title for k in known}
    people = [k for k in known if k.ref.startswith("person/")]
    by_ref = {k.ref: k for k in known}
    skip = _linked(held) | {r["target"] for r in _rows(held)}
    found = [c for c in candidates(event_title=event_title, opening=opening, known=known, search=_search(ctx, 5)) if c.ref not in skip]
    scored = [score(by_ref[c.ref], event_title=event_title, turns=turns, rivals=people) for c in found if c.ref in by_ref]
    strong = [e for e in scored if e.tier == "strong"]
    weak = [e for e in scored if e.tier == "weak"]
    if len(weak) > room:
        return "deferred", {"linked": 0, "asked": 0}
    rows = _rows(held)
    add: dict[str, list[str]] = {}
    for evidence in strong:
        rows.append(_row(evidence, method="title" if evidence.in_title else "mentions", status="auto", run=run))
        add.setdefault(_FIELD[evidence.ref.split("/", 1)[0]], []).append(evidence.ref)
    rows.extend(_row(e, method="mentions", status="proposed", run=run) for e in weak)
    fields: dict[str, Any] = {"attribution": None}
    if rows:
        fields["attributions"] = rows
    ctx.update(ref=ref, version=held.meta.version, fields=fields, **({"add": add} if add else {}))
    for evidence in weak:
        _ask(ctx, held, evidence, titles[evidence.ref])
    return "attributed", {"linked": len(strong), "asked": len(weak)}


def run(ctx: JobCtx, args: dict[str, Any]) -> dict[str, Any]:
    started = time.monotonic()
    stop_after = args.get("stop_after_seconds", _STOP_AFTER_SECONDS)
    run_id = f"{ASKER}:{datetime.now(UTC).strftime('%Y%m%dT%H%M%SZ')}"
    asks = _my_asks(ctx)
    answered = _apply_answers(ctx, asks)
    open_asks = sum(not a.fields.get("answer") for a in asks)
    refs = [row.ref for row in _paged(ctx, type_="conversation", where={"attribution": "pending", "medium": "call"}, order="when")]
    known: list[Known] = _known(ctx) if refs else []
    prior = failure_asks(ctx, ASKER)
    totals = {"attributed": 0, "linked": 0, "asked": 0, "deferred": 0, "failed": 0}
    for ref in refs:
        if time.monotonic() - started >= stop_after:
            break
        try:
            outcome, counts = _attribute(ctx, ref, known, run_id, _MAX_OPEN_ASKS - open_asks)
        except A2KayError as exc:
            ensure_failure_ask(ctx, ASKER, exc, ref=ref)
            totals["failed"] += 1
        else:
            totals[outcome] += 1
            totals["linked"] += counts["linked"]
            totals["asked"] += counts["asked"]
            open_asks += counts["asked"]
    if refs and not totals["failed"]:
        resolve_failure_asks(ctx, prior)
    return {**totals, "answered": answered, "run": run_id}
