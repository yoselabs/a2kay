from __future__ import annotations

import json
import time
from dataclasses import replace
from datetime import date, datetime
from typing import TYPE_CHECKING, cast

from pydantic import TypeAdapter

from a2kay.core.calls.call_commitments import (
    CallPack,
    Candidate,
    Filed,
    PackPerson,
    PackProject,
    PackSpeaker,
    already_filed,
    choose_parent,
    duplicate_title,
    locate,
    near,
    resolve_due,
    resolve_party,
)
from a2kay.core.entity import parse_timestamp
from a2kay.core.sensitivity import rank
from a2kay.core.typed_errors import A2KayError, InvalidArgumentError, ModelBudgetExceededError, ValidationFailedError, VersionConflictError
from a2kay.services.jobs import call_commitment_prompts
from a2kay.services.jobs.answers.notes import REFUSED_ANSWER, note_unapplied_answer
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
_CONVERSATION_URI = "kay://entity/"

SAME = "same"
DIFFERENT = "different"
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
    sensitivity = held.sensitivity or held.fields.get("sensitivity")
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


def filed_tasks(ctx: JobCtx) -> list[Filed]:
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


def filed_saying(ctx: JobCtx, filed: list[Filed], cand: Candidate) -> Filed | None:
    return already_filed([_loaded(ctx, t) for t in filed if cand.conversation in t.derived_from], cand.conversation, cand.at, cand.quote)


def file_task(ctx: JobCtx, cand: Candidate, similar: Sequence[str] = (), *, distinct: bool = False) -> str | None:
    body = f"> {cand.quote}\n"
    if similar:
        body += "\nThis may be the same commitment as " + ", ".join(f"[[{ref}]]" for ref in similar) + ".\n"
    titles = [cand.title]
    if similar or distinct:
        source = cand.conversation + (f" at {cand.at}" if cand.at is not None else "")
        titles.append(f"{cand.title} ({source})")
    for title in titles:
        try:
            return ctx.create(type_="task", title=title, parent=cand.parent, fields=cand.task_fields(), body=body).ref
        except ValidationFailedError as exc:
            if not duplicate_title(exc.details.get("findings")):
                raise
    return None


def merge_saying(ctx: JobCtx, ref: str, cand: Candidate) -> None:
    excerpt: dict[str, object] = {"record": cand.conversation, "quote": cand.quote, **({"at": cand.at} if cand.at is not None else {})}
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
    named = task if isinstance(task, str) and task in refs else None
    if task is not None and named is None:
        return "unsure", None
    if verdict == DIFFERENT:
        return DIFFERENT, None
    if verdict == SAME and named:
        return SAME, named
    return "unsure", named


def _read(ctx: JobCtx, ref: str, filed: list[Filed], results: list[dict[str, str]]) -> bool:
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
        if filed_saying(ctx, filed, cand) is not None:
            results.append({"ref": ref, "outcome": "unchanged", "at": cand.at or ""})
            continue
        similar: list[str] = []
        options = near(cand.title, cand.assignee, filed, ref)
        if options:
            verdict, task = _judge(ctx, cand, options)
            if verdict == SAME and task:
                merge_saying(ctx, task, cand)
                results.append({"ref": ref, "outcome": "merged", "task": task})
                filed[:] = filed_tasks(ctx)
                continue
            if verdict != DIFFERENT:
                similar = [t.ref for t in options]
        created = file_task(ctx, cand, similar)
        if created is None:
            results.append({"ref": ref, "outcome": "unchanged", "at": cand.at or ""})
        else:
            results.append({"ref": ref, "outcome": "filed", "task": created})
        filed[:] = filed_tasks(ctx)
    return True


def _calls(ctx: JobCtx) -> list[tuple[str, date]]:
    return [
        (row.ref, started.date())
        for row in paged(ctx, type_="conversation", where={"medium": "call"}, order="when", fields=["started_at"])
        if (started := parse_timestamp((row.fields or {}).get("started_at"))) is not None
    ]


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
        floor = date.min
    elif isinstance(since, str):
        try:
            floor = datetime.fromisoformat(since).date()
        except ValueError:
            msg = f"since {since!r} is not a date"
            raise InvalidArgumentError(msg) from None
    else:
        msg = f"since {since!r} is not a date"
        raise InvalidArgumentError(msg)
    held = {c for task in filed for c in task.derived_from}
    return [ref for ref, day in _calls(ctx) if day >= floor and ref not in held]


def run(ctx: JobCtx, args: dict[str, object]) -> dict[str, object]:
    apply_answers(ctx)
    started = time.monotonic()
    given_stop = args.get("stop_after_seconds", _STOP_AFTER_SECONDS)
    stop_after = given_stop if isinstance(given_stop, int | float) else _STOP_AFTER_SECONDS
    given = args.get("limit")
    limit = int(given) if isinstance(given, int | str) and given else None
    results: list[dict[str, str]] = []
    prior = failure_asks(ctx, _JOB)
    filed = filed_tasks(ctx)
    pending = old_asks(ctx)
    held = {str(_PAYLOAD.validate_python(a.fields.get("payload") or {}).get("key", "")).split("@", 1)[0] for a in pending}
    targets = [ref for ref in _targets(ctx, args, filed) if ref not in held]
    read = started_calls = 0
    for ref in targets:
        if (limit is not None and started_calls >= limit) or time.monotonic() - started >= stop_after:
            break
        started_calls += 1
        try:
            read += _read(ctx, ref, filed, results)
        except ModelBudgetExceededError as exc:
            budget = exc.details.get("limit")
            if isinstance(budget, int) and not isinstance(budget, bool) and budget > 0 and "day" in exc.details:
                results.append({"ref": ref, "outcome": "deferred", "reason": str(exc)})
                break
            results.append({"ref": ref, "outcome": "blocked", "reason": str(exc), "ask": ensure_failure_ask(ctx, _JOB, exc, ref=ref)})
            break
        except A2KayError as exc:
            results.append({"ref": ref, "outcome": "failed", "reason": str(exc), "ask": ensure_failure_ask(ctx, _JOB, exc, ref=ref)})
    count = {
        o: sum(r["outcome"] == o for r in results)
        for o in ("filed", "merged", "asked", "unchanged", "skipped", "failed", "blocked", "deferred")
    }
    if read and not any(count[k] for k in ("failed", "blocked", "deferred")):
        resolve_failure_asks(ctx, prior)
    return {"read": read, **count, "remaining": max(len(targets) - started_calls + count["deferred"], 0), "results": results}


_PAYLOAD = TypeAdapter(dict[str, object])
_ITEMS = TypeAdapter(list[object])
_ROWS = TypeAdapter(list[dict[str, object]])


def apply_answer(ctx: JobCtx, payload: dict[str, object], answer: object) -> str | None:
    raw = payload.get("candidate")
    if not isinstance(raw, dict):
        return "no candidate commitment to file"
    if answer and answer not in {"same", "different"}:
        return "unknown commitment answer"
    cand = Candidate.from_payload(_PAYLOAD.validate_python(raw))
    if not cand.title.strip() or not cand.quote.strip() or not cand.conversation.startswith("conversation/"):
        return "the candidate has no title, saying or source conversation"
    source = ctx.read(ref=cand.conversation)
    sensitivity = source.sensitivity or source.fields.get("sensitivity")
    if isinstance(sensitivity, str) and rank(sensitivity) > rank(cand.sensitivity):
        cand = replace(cand, sensitivity=sensitivity)
    filed = filed_tasks(ctx)
    if filed_saying(ctx, filed, cand) is not None:
        return None
    target = _ref(payload.get("task"))
    reason = None
    if answer == "same":
        if not target.startswith("task/"):
            return "the answer names no task to merge into"
        merge_saying(ctx, target, cand)
    else:
        similar = [target] if not answer and target.startswith("task/") else []
        if file_task(ctx, cand, similar, distinct=answer == "different") is None:
            reason = "the task title and source-qualified title are already taken; candidate unchanged"
    return reason


def old_asks(ctx: JobCtx) -> list[EntityRead]:
    return [ctx.read(ref=row.ref) for row in paged(ctx, type_="ask", where={"asked_by": "read-the-call:match"})]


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
