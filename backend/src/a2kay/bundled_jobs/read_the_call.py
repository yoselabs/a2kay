from __future__ import annotations

import json
import time
from dataclasses import asdict
from datetime import UTC, date, datetime, timedelta
from typing import TYPE_CHECKING, cast

from a2kay.core.calls.call_commitments import (
    CallPack,
    Candidate,
    Filed,
    PackPerson,
    PackProject,
    PackSpeaker,
    already_filed,
    choose_parent,
    locate,
    near,
    resolve_due,
    resolve_party,
)
from a2kay.core.entity import parse_timestamp
from a2kay.core.typed_errors import A2KayError, InvalidArgumentError, ModelBudgetExceededError, NotFoundError, VersionConflictError
from a2kay.services.jobs import call_commitment_prompts
from a2kay.services.jobs.call_candidates import paged
from a2kay.services.jobs.call_pack import closed_roster, read_pack
from a2kay.services.jobs.failure_asks import ensure_failure_ask, failure_asks, resolve_failure_asks

if TYPE_CHECKING:
    from collections.abc import Sequence

    from a2kay.jobsdk import JobCtx
    from a2kay.wire.models import EntityRead

_JOB = "read-the-call"
__a2kay_job__ = {
    "name": "read-the-call",
    "needs": ["llm"],
    "llm_provider": "codex-cli",
    "kinds": ["conversation", "task", "project", "person", "ask"],
    "schedule": "6h",
    "triggers": ["conversation.created"],
    "timeout_seconds": 900,
}

_STOP_AFTER_SECONDS = 420
_WRITE_ATTEMPTS = 3
_SWEEP_DAYS = 3
_CONVERSATION_URI = "kay://entity/"

MATCH_ASKER = "read-the-call:match"
SAME = "same"
DIFFERENT = "different"
_VERDICTS = (SAME, DIFFERENT, "unsure")
_FIRMNESS = ("unaccepted", "hedged", "firm")
_PROMPT_BYTES = 250_000
_EVIDENCE = "Evidence follows as JSON:\n"
_EXTRACT = call_commitment_prompts.EXTRACT
_JUDGE = call_commitment_prompts.JUDGE


def _ref(value: object) -> str:
    return str(cast("dict[str, object]", value)["ref"] if isinstance(value, dict) else value)


def _refs(value: object) -> tuple[str, ...]:
    if value is None or value == "":
        return ()
    if isinstance(value, (str, dict)):
        return (_ref(value),)
    return tuple(_ref(v) for v in cast("Sequence[object]", value)) if isinstance(value, (list, tuple)) else ()


def _surroundings(ctx: JobCtx, held: EntityRead) -> CallPack:
    built = read_pack(ctx, held.ref)
    if built.date is None:
        msg = f"{held.ref} has no start time to date its relative words from"
        raise InvalidArgumentError(msg)
    return CallPack(
        date.fromisoformat(built.date),
        tuple(PackProject(p.ref, p.title, p.aliases) for p in closed_roster(ctx)),
        tuple(PackPerson(p.ref, p.name, (), p.projects) for p in built.people),
        tuple(PackSpeaker(s.label, s.person) for s in built.speakers),
        tuple(p.ref for p in built.roster),
    )


def _transcript(ctx: JobCtx, held: EntityRead) -> str:
    records = cast("list[dict[str, object]]", held.fields.get("records", []))
    produced = {str(r["file"]): str(r.get("produced_at") or "") for r in records if r.get("kind") == "transcript"}
    attachments = sorted((a for a in held.meta.attachments if a.role == "transcript"), key=lambda a: produced.get(a.name, ""))
    if not attachments:
        msg = f"{held.ref} has no transcript attachment"
        raise InvalidArgumentError(msg)
    data = ctx.attachment(ref=held.ref, name=attachments[-1].name).bytes
    if data is None:
        msg = f"transcript {attachments[-1].name} of {held.ref} is unavailable"
        raise InvalidArgumentError(msg)
    return data.decode("utf-8", errors="replace")


def _json_object(text: str) -> dict[str, object]:
    start, end = text.find("{"), text.rfind("}")
    try:
        value = json.loads(text[start : end + 1]) if 0 <= start < end else None
    except ValueError:
        value = None
    if not isinstance(value, dict):
        msg = "the model's answer is not one JSON object"
        raise InvalidArgumentError(msg)
    return cast("dict[str, object]", value)


def _extract_prompt(held: EntityRead, around: CallPack, transcript: str) -> str:
    evidence = {
        "call_date": around.call_date.isoformat(),
        "title": held.title,
        "roster": [{"ref": p.ref, "title": p.title, "aliases": list(p.aliases)} for p in around.roster],
        "people": [{"name": p.title, "aliases": list(p.aliases), "projects": list(p.projects)} for p in around.people],
        "speakers": [
            {"label": s.label, "is": s.person and next((p.title for p in around.people if p.ref == s.person), None)}
            for s in around.speakers
        ],
        "unmatched_speakers": list(around.unmatched),
        "transcript": transcript,
    }
    prompt = _EXTRACT + _EVIDENCE + json.dumps(evidence, ensure_ascii=False)
    if len(prompt.encode()) > _PROMPT_BYTES:
        msg = "call exceeds the filing prompt bound; left unread without truncating evidence"
        raise InvalidArgumentError(msg)
    return prompt


def _commitments(answer: str) -> list[dict[str, object]]:
    raw = _json_object(answer).get("commitments")
    if not isinstance(raw, list):
        msg = 'the model\'s answer has no "commitments" list'
        raise InvalidArgumentError(msg)
    items = cast("list[object]", raw)
    for item in items:
        if not isinstance(item, dict) or not isinstance(item.get("title"), str) or not isinstance(item.get("quote"), str):
            msg = "every commitment needs a title and a quote, as text"
            raise InvalidArgumentError(msg)
        firm = cast("dict[str, object]", item).get("firmness")
        if firm not in _FIRMNESS:
            msg = f"firmness {firm!r} is none of {', '.join(_FIRMNESS)}"
            raise InvalidArgumentError(msg)
    return cast("list[dict[str, object]]", items)


def _candidate(item: dict[str, object], held: EntityRead, around: CallPack, transcript: str) -> Candidate | None:
    quote = str(item["quote"]).strip()
    at = locate(quote, transcript)
    if at is None:
        return None
    assignee, label = resolve_party(_text(item.get("assignee")), around)
    owed_to: list[str] = []
    for said in cast("list[object]", item.get("owed_to") or []):
        ref, _ = resolve_party(_text(said), around)
        if ref is not None and ref not in owed_to:
            owed_to.append(ref)
    due = resolve_due(_text(item.get("due_words")), around.call_date)
    words = f"{item['title']} {quote}"
    sensitivity = held.fields.get("sensitivity")
    return Candidate(
        conversation=held.ref,
        title=str(item["title"]).strip(),
        quote=quote,
        at=at,
        parent=choose_parent(_text(item.get("project")), words, around),
        assignee=assignee,
        owed_to=tuple(owed_to),
        owed_by=label if assignee is None else None,
        firmness=str(item["firmness"]),
        due=due.day.isoformat() if due else None,
        due_approximate=bool(due and due.approximate),
        sensitivity=str(sensitivity) if sensitivity else None,
    )


def _text(value: object) -> str | None:
    return value.strip() if isinstance(value, str) and value.strip() else None


def _filed(ctx: JobCtx) -> list[Filed]:
    tasks: list[Filed] = []
    for row in paged(ctx, type_="task", fields=["status", "derived_from", "assignee"]):
        fields = row.fields or {}
        assignee = fields.get("assignee")
        tasks.append(
            Filed(
                row.ref,
                row.title or row.ref,
                _text(fields.get("status")) or row.status,
                _refs(fields.get("derived_from")),
                (),
                _ref(assignee) if assignee else None,
            )
        )
    return tasks


def _loaded(ctx: JobCtx, task: Filed) -> Filed:
    held = ctx.read(ref=task.ref)
    excerpts = tuple(
        (_ref(e.get("record")), _text(e.get("at")), _text(e.get("quote")))
        for e in cast("list[dict[str, object]]", held.fields.get("excerpts") or [])
        if e.get("record")
    )
    return Filed(task.ref, task.title, task.status, task.derived_from, excerpts, task.assignee)


def _saying(ctx: JobCtx, filed: list[Filed], cand: Candidate) -> Filed | None:
    return already_filed([_loaded(ctx, t) for t in filed if cand.conversation in t.derived_from], cand.conversation, cand.at, cand.quote)


def _file(ctx: JobCtx, cand: Candidate) -> str:
    fields: dict[str, object] = {
        "status": "proposed",
        "trust": "low",
        "firmness": cand.firmness,
        "derived_from": [cand.conversation],
        "excerpts": [{"record": cand.conversation, "at": cand.at, "quote": cand.quote}],
    }
    given = {"assignee": cand.assignee, "owed_by": cand.owed_by, "due": cand.due, "sensitivity": cand.sensitivity}
    fields.update({name: value for name, value in given.items() if value})
    if cand.owed_to:
        fields["owed_to"] = list(cand.owed_to)
    if cand.due is None:
        fields["urgency"] = "later"
    elif cand.due_approximate:
        fields["due_approximate"] = True
    created = ctx.create(type_="task", title=cand.title, parent=cand.parent, fields=fields, body=f"> {cand.quote}\n")
    return created.ref


def _merge(ctx: JobCtx, ref: str, cand: Candidate) -> None:
    excerpt: dict[str, object] = {"record": cand.conversation, "at": cand.at, "quote": cand.quote}
    for attempt in range(_WRITE_ATTEMPTS):
        held = ctx.read(ref=ref)
        excerpts = [{**e, "record": _ref(e["record"])} for e in cast("list[dict[str, object]]", held.fields.get("excerpts") or [])]
        if any(all(e.get(key) == value for key, value in excerpt.items()) for e in excerpts):
            return
        excerpts.append(excerpt)
        add: dict[str, list[str]] = (
            {} if cand.conversation in _refs(held.fields.get("derived_from")) else {"derived_from": [cand.conversation]}
        )
        try:
            ctx.update(ref=ref, version=held.meta.version, fields={"excerpts": excerpts}, **({"add": add} if add else {}))
        except VersionConflictError:
            if attempt == _WRITE_ATTEMPTS - 1:
                raise
        else:
            return


def _judge(ctx: JobCtx, cand: Candidate, options: list[Filed]) -> tuple[str, str | None]:
    listed = [{"ref": t.ref, "title": t.title, "said": [q for _, _, q in _loaded(ctx, t).excerpts if q][:2]} for t in options]
    prompt = (
        _JUDGE + _EVIDENCE + json.dumps({"heard": {"title": cand.title, "quote": cand.quote}, "open_tasks": listed}, ensure_ascii=False)
    )
    text = ctx.llm.complete(prompt)
    try:
        answer = _json_object(text)
    except InvalidArgumentError:
        ctx.llm.reject(prompt)
        raise
    verdict, task = answer.get("verdict"), answer.get("task")
    refs = {t.ref for t in options}
    if verdict == DIFFERENT:
        return DIFFERENT, None
    if verdict == SAME and task in refs:
        return SAME, task
    return "unsure", task if task in refs else None


def _key(cand: Candidate) -> str:
    return f"{cand.conversation}@{cand.at}"


def _match_asks(ctx: JobCtx) -> list[EntityRead]:
    rows: list[EntityRead] = []
    cursor: str | None = None
    while True:
        page = ctx.graph.query(type_="ask", where={"asked_by": MATCH_ASKER}, limit=200, cursor=cursor)
        rows.extend(ctx.read(ref=r.ref) for r in page.items)
        cursor = page.next_cursor
        if not cursor:
            return rows


def _ask(ctx: JobCtx, cand: Candidate, task: str | None, options: list[Filed]) -> str:
    target = task or options[0].ref
    title = f"Is “{cand.title}” the same commitment as {target}?"[:300]
    others = ", ".join(t.ref for t in options if t.ref != target)
    body = (
        f"Heard in {cand.conversation} at {cand.at}: “{cand.quote}”\n\n"
        f"It resembles {target}" + (f" (also {others})" if others else "") + ". Answer `same` to add this call to that task, "
        "or `different` to file it as a task of its own.\n"
    )
    return ctx.create(
        type_="ask",
        title=title,
        fields={
            "asked_by": MATCH_ASKER,
            "options": [SAME, DIFFERENT],
            "about": [cand.conversation, target],
            "payload": {"key": _key(cand), "task": target, "candidate": asdict(cand)},
        },
        body=body,
    ).ref


def _payload(ask: EntityRead) -> dict[str, object]:
    return cast("dict[str, object]", ask.fields.get("payload") or {})


def _apply_answers(ctx: JobCtx, filed: list[Filed], results: list[dict[str, str]]) -> None:
    for ask in _match_asks(ctx):
        answer = ask.fields.get("answer")
        payload = _payload(ask)
        if answer not in {SAME, DIFFERENT} or not isinstance(payload.get("candidate"), dict):
            continue
        cand = Candidate.from_payload(cast("dict[str, object]", payload["candidate"]))
        try:
            if _saying(ctx, filed, cand) is not None:
                pass
            elif answer == SAME:
                _merge(ctx, str(payload["task"]), cand)
                results.append({"ref": cand.conversation, "outcome": "merged", "task": str(payload["task"])})
            else:
                ref = _file(ctx, cand)
                results.append({"ref": cand.conversation, "outcome": "filed", "task": ref})
            ctx.delete(ref=ask.ref, version=ask.meta.version)
        except NotFoundError:
            continue
        except VersionConflictError:
            continue
        except A2KayError as exc:
            results.append({"ref": cand.conversation, "outcome": "failed", "reason": str(exc)})
    filed[:] = _filed(ctx)


def _read(ctx: JobCtx, ref: str, filed: list[Filed], asked: set[str], results: list[dict[str, str]]) -> bool:
    held = ctx.read(ref=ref)
    if not any(a.role == "transcript" for a in held.meta.attachments):
        results.append({"ref": ref, "outcome": "skipped", "reason": "no transcript yet"})
        return False
    around = _surroundings(ctx, held)
    transcript = _transcript(ctx, held)
    prompt = _extract_prompt(held, around, transcript)
    answer = ctx.llm.complete(prompt)
    try:
        items = _commitments(answer)
    except InvalidArgumentError:
        ctx.llm.reject(prompt)
        raise
    for item in items:
        cand = _candidate(item, held, around, transcript)
        if cand is None:
            results.append({"ref": ref, "outcome": "skipped", "reason": f"quote not in the transcript: {str(item['quote'])[:80]}"})
            continue
        if _saying(ctx, filed, cand) is not None or _key(cand) in asked:
            results.append({"ref": ref, "outcome": "unchanged", "at": cand.at or ""})
            continue
        options = near(cand.title, cand.assignee, filed, ref)
        if options:
            verdict, task = _judge(ctx, cand, options)
            if verdict == SAME and task:
                _merge(ctx, task, cand)
                results.append({"ref": ref, "outcome": "merged", "task": task})
                filed[:] = _filed(ctx)
                continue
            if verdict != DIFFERENT:
                results.append({"ref": ref, "outcome": "asked", "ask": _ask(ctx, cand, task, options)})
                asked.add(_key(cand))
                continue
        created = _file(ctx, cand)
        results.append({"ref": ref, "outcome": "filed", "task": created})
        filed[:] = _filed(ctx)
    return True


def _calls(ctx: JobCtx) -> list[tuple[str, date]]:
    found: list[tuple[str, date]] = []
    for row in paged(ctx, type_="conversation", where={"medium": "call"}, order="when", fields=["started_at"]):
        started = parse_timestamp((row.fields or {}).get("started_at"))
        if started is not None:
            found.append((row.ref, started.date()))
    return found


def _held(filed: list[Filed], ctx: JobCtx) -> set[str]:
    refs = {c for task in filed for c in task.derived_from}
    refs |= {str(_payload(ask).get("key")).split("@", 1)[0] for ask in _match_asks(ctx)}
    return refs


def _targets(ctx: JobCtx, args: dict[str, object], filed: list[Filed]) -> list[str]:
    named = args.get("conversations")
    if isinstance(named, list) and named:
        return [str(r) for r in cast("list[object]", named)]
    uris = args.get("node_uris")
    if isinstance(uris, list) and uris:
        wanted = {f"{u.removeprefix(_CONVERSATION_URI)}" for u in map(str, cast("list[object]", uris)) if u.startswith(_CONVERSATION_URI)}
        return [ref for ref, _ in _calls(ctx) if ref in wanted]
    since = args.get("since")
    if since is None:
        floor = datetime.now(UTC).date() - timedelta(days=_SWEEP_DAYS)
    elif isinstance(since, str):
        try:
            floor = datetime.fromisoformat(since).date()
        except ValueError:
            msg = f"since {since!r} is not a date"
            raise InvalidArgumentError(msg) from None
    else:
        msg = f"since {since!r} is not a date"
        raise InvalidArgumentError(msg)
    held = _held(filed, ctx)
    return [ref for ref, day in _calls(ctx) if day >= floor and ref not in held]


def run(ctx: JobCtx, args: dict[str, object]) -> dict[str, object]:
    started = time.monotonic()
    given_stop = args.get("stop_after_seconds", _STOP_AFTER_SECONDS)
    stop_after = given_stop if isinstance(given_stop, int | float) else _STOP_AFTER_SECONDS
    given = args.get("limit")
    limit = int(given) if isinstance(given, int | str) and given else None
    results: list[dict[str, str]] = []
    prior = failure_asks(ctx, _JOB)
    filed = _filed(ctx)
    targets = _targets(ctx, args, filed)
    _apply_answers(ctx, filed, results)
    asked = {str(_payload(a).get("key")) for a in _match_asks(ctx)}
    read = 0
    started_calls = 0
    for ref in targets:
        if (limit is not None and started_calls >= limit) or time.monotonic() - started >= stop_after:
            break
        started_calls += 1
        try:
            read += _read(ctx, ref, filed, asked, results)
        except ModelBudgetExceededError as exc:
            results.append({"ref": ref, "outcome": "blocked", "reason": str(exc), "ask": ensure_failure_ask(ctx, _JOB, exc, ref=ref)})
            break
        except A2KayError as exc:
            results.append({"ref": ref, "outcome": "failed", "reason": str(exc), "ask": ensure_failure_ask(ctx, _JOB, exc, ref=ref)})
    count = {o: sum(r["outcome"] == o for r in results) for o in ("filed", "merged", "asked", "unchanged", "skipped", "failed", "blocked")}
    if read and not count["failed"] and not count["blocked"]:
        resolve_failure_asks(ctx, prior)
    return {"read": read, **count, "remaining": max(len(targets) - started_calls, 0), "results": results}
