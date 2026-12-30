from __future__ import annotations

import shutil
import tempfile
from contextlib import nullcontext
from pathlib import Path
from typing import TYPE_CHECKING

from pydantic import TypeAdapter

from a2kay.app import build_components
from a2kay.bundled_jobs import adopt_inbox, attribute_calls, match_evidence, read_the_call
from a2kay.core.calls.call_context import Call, entered
from a2kay.core.error_root import A2KayError
from a2kay.jobsdk.ctx import JobContext
from a2kay.services.jobs.call_candidates import paged
from a2kay_migrations.migrate import _not_a_note_or_kind_file

if TYPE_CHECKING:
    from collections.abc import Callable
    from contextlib import AbstractContextManager

    from a2kay.core.vault.layout import VaultLayout
    from a2kay.jobsdk import JobCtx
    from a2kay.jobsdk.ctx import QueueJobCtx
    from a2kay.wire.models import EntityRead

_PAYLOAD = TypeAdapter(dict[str, object])

_ASKERS = ("adopt-inbox", "attribute-calls", "read-the-call:match", "match-evidence")


def retire_asks(
    layout: VaultLayout,
    say: Callable[[str], None],
    *,
    apply: bool = False,
    finish: Callable[[], AbstractContextManager[None]] | None = None,
) -> None:
    if apply:
        _retire(layout, say, finish=finish)
        return
    with tempfile.TemporaryDirectory() as scratch:
        root = Path(scratch)
        vault = root / "vault"
        shutil.copytree(layout.vault_root, vault, ignore=_not_a_note_or_kind_file)
        trial = type(layout).resolve(layout.instance, vault, root / "config")
        _retire(trial, lambda sentence: say(f"would {sentence}"))
    say("dry run: nothing was written; use --retire-asks --apply to retire these asks")


def _retire(
    layout: VaultLayout,
    say: Callable[[str], None],
    *,
    finish: Callable[[], AbstractContextManager[None]] | None = None,
) -> None:
    components = build_components(layout.instance, layout.vault_root, layout.config_root)
    try:
        ctx = JobContext(
            entity_router=components.entity_router,
            graph_router=components.graph_router,
            meta_router=components.meta_router,
            job="migrate",
        )
        with entered(Call(principal="cli", sensitivity=False)), finish() if finish else nullcontext():
            for asker in _ASKERS:
                outcomes = [_retire_one(ctx, asker, row.ref, say) for row in paged(ctx, type_="ask", where={"asked_by": asker})]
                retired, kept = outcomes.count(True), outcomes.count(False)
                say(f"{asker}: retired {retired}, kept {kept}")
    finally:
        components.close()


def _retire_one(ctx: QueueJobCtx, asker: str, ref: str, say: Callable[[str], None]) -> bool:
    try:
        ask = ctx.read(ref=ref)
        reason = _settle(ctx, asker, ask)
        if reason is None:
            ctx.delete(ref=ask.ref, version=ask.meta.version)
    except (A2KayError, OSError, KeyError, TypeError, ValueError) as exc:
        reason = f"could not fully apply it: {exc}"
    if reason is not None:
        say(f"keep {ref}: {reason}")
        return False
    say(f"retire {ref} ({asker})")
    return True


def _ref(value: object) -> str:
    raw = value.get("ref", "") if isinstance(value, dict) else value
    return str(raw or "").removeprefix("kay://entity/").removeprefix("[[").removesuffix("]]").split("|", 1)[0].strip()


def _payload(ask: EntityRead) -> dict[str, object]:
    raw = ask.fields.get("payload")
    return _PAYLOAD.validate_python(raw) if isinstance(raw, dict) else {}


def _settle(ctx: QueueJobCtx, asker: str, ask: EntityRead) -> str | None:
    answer = ask.fields.get("answer")
    payload = _payload(ask)
    if asker == "read-the-call:match":
        return read_the_call.apply_answer(ctx, payload, answer)
    if not answer:
        if asker == "adopt-inbox" and not ctx.has_queue("inbox"):
            return "run a2kay migrate first: inbox has no review queue"
        return (
            "the directly linked document still needs the owner's evidence judgment"
            if asker == "match-evidence" and _still_eligible(ctx, payload)
            else None
        )
    if asker == "adopt-inbox":
        return adopt_inbox.apply_answer(ctx, ask, str(answer))
    if asker == "attribute-calls":
        return attribute_calls.apply_answer(ctx, payload, answer)
    return _evidence(ctx, payload, answer)


def _evidence(ctx: JobCtx, payload: dict[str, object], answer: object) -> str | None:
    field = {"supports": "evidence", "contradicts": "counter_evidence", "unrelated": "rejected_evidence"}.get(str(answer))
    if field is None or not payload.get("link"):
        return "unknown evidence answer or missing document link"
    assessment = ctx.read(ref=_ref(payload.get("assessment")))
    ctx.read(ref=_ref(payload["link"]))
    ctx.update(ref=assessment.ref, version=assessment.meta.version, add={field: [str(payload["link"])]})
    return None


def _still_eligible(ctx: JobCtx, payload: dict[str, object]) -> bool:
    assessment = "kay://entity/" + _ref(payload.get("assessment"))
    document = "kay://entity/" + _ref(payload.get("document"))
    if assessment not in match_evidence.open_assessments(ctx):
        return False
    held = match_evidence.read_entity(ctx, document)
    if held is None or not match_evidence.is_document(held) or (assessment, document) in match_evidence.answered_pairs(ctx):
        return False
    walked = ctx.graph.walk(type_="assessment", id_=assessment.rsplit("/", 1)[1], steps=1)
    truncated = walked.get("truncated") if isinstance(walked, dict) else getattr(walked, "truncated", False)
    if truncated:
        msg = "the direct-link walk was truncated; keep the ask until the pair can be checked completely"
        raise ValueError(msg)
    return document in match_evidence.direct_links(ctx, assessment)
