from __future__ import annotations

import hashlib
import os
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING

from pydantic import TypeAdapter

from a2kay.core.error_root import A2KayError
from a2kay.core.typed_errors import ValidationFailedError
from a2kay.services.jobs.answers.notes import REFUSED_ANSWER, note_unapplied_answer
from a2kay.services.jobs.call_candidates import paged
from a2kay.vaultfiles.attachments import (
    _MAX_ATTACHMENT_BYTES,
    _media_type_allowed,
    _resolve_media_type,
)
from a2kay.wire.models import Attach

if TYPE_CHECKING:
    from a2kay.jobsdk.ctx import QueueJobCtx as JobCtx
    from a2kay.wire.models import EntityRead


INBOX_KIND = "inbox"

__a2kay_job__: dict[str, object] = {
    "name": "adopt-inbox",
    "kinds": ["inbox", "ask"],
    "schedule": "2m",
    "triggers": [],
    "timeout_seconds": 300,
}

_SETTLE_SECONDS = 30.0

_SKIP_SUFFIXES = (".part", ".tmp", ".crdownload", ".download", ".icloud")

IMPORTED = "Imported"
FAILED = "Failed"

_REFUSED = frozenset({"too_large", "type_not_allowed"})


def _name_skip_reason(name: str) -> str | None:
    if name.startswith((".", "~$")):
        return "hidden_or_lock_file"
    if name.endswith(_SKIP_SUFFIXES):
        return "partial_or_placeholder"
    return None


def _adopted_as(ctx: JobCtx, digest: str) -> str | None:
    found = ctx.graph.query(type_=INBOX_KIND, where={"sha256": digest}, limit=1).items
    return found[0].ref if found else None


def _free_name(folder: Path, name: str) -> Path:
    target = folder / name
    stem, suffix = Path(name).stem, Path(name).suffix
    n = 2
    while target.exists():
        target = folder / f"{stem} ({n}){suffix}"
        n += 1
    return target


def _move(entry: Path, folder: str, *, reason: str | None = None) -> str:
    queue = entry.parent / folder
    queue.mkdir(exist_ok=True)
    target = _free_name(queue, entry.name)
    entry.rename(target)
    if reason is not None:
        (queue / f"{target.name}.reason.txt").write_text(reason + "\n", encoding="utf-8")
    return f"{folder}/{target.name}"


def _inbox(ctx: JobCtx, entry: Path, digest: str) -> tuple[str, str]:
    fields = {
        "status": "new",
        "subtype": "file",
        "source": "drop",
        "sha256": digest,
        "origin_path": str(entry),
        "arrived_at": datetime.now(UTC).isoformat(),
    }
    attach = Attach(local_file=str(entry), name=entry.name, role="source")
    try:
        return ctx.create(type_=INBOX_KIND, title=entry.name, fields=fields, attach=attach).ref, entry.name
    except ValidationFailedError as exc:
        found = exc.details.get("findings")
        findings: list[object] = found if isinstance(found, list) else []
        if not any(isinstance(f, dict) and f.get("check") == "duplicate_entity" for f in findings):
            raise
    title = f"{entry.name} ({digest[:8]})"
    return ctx.create(type_=INBOX_KIND, title=title, fields=fields, attach=attach).ref, title


def _skip_reason(entry: Path, now: float) -> str | None:
    by_name = _name_skip_reason(entry.name)
    if by_name is not None:
        return by_name
    if not entry.is_file():
        return "not_a_file"
    stat = entry.stat()
    if stat.st_size == 0:
        return "zero_byte"
    if now - stat.st_mtime < _SETTLE_SECONDS:
        return "not_settled"
    if stat.st_size > _MAX_ATTACHMENT_BYTES:
        return "too_large"
    return None if _media_type_allowed(_resolve_media_type(entry.name, None)) else "type_not_allowed"


def run(ctx: JobCtx, args: dict[str, object]) -> dict[str, object]:  # noqa: ARG001
    apply_answers(ctx)
    configured = os.environ.get("A2KAY_INBOX_DIR", "").strip()
    if not configured:
        return {"adopted": 0, "skipped": "no inbox configured"}
    inbox_dir = Path(configured).expanduser()
    if not inbox_dir.is_dir():
        return {"adopted": 0, "skipped": "no inbox configured"}

    now = time.time()
    known: dict[str, str] = {}
    results = []
    adopted = 0

    for entry in sorted(inbox_dir.iterdir(), key=lambda p: p.name):
        if entry.is_dir() and entry.name in {IMPORTED, FAILED}:
            continue
        reason = _skip_reason(entry, now)
        if reason is not None:
            result: dict[str, object] = {"name": entry.name, "adopted": False, "reason": reason}
            if reason in _REFUSED:
                result["moved_to"] = _move(entry, FAILED, reason=reason)
            results.append(result)
            continue

        digest = hashlib.sha256(entry.read_bytes()).hexdigest()
        existing = known.get(digest) or _adopted_as(ctx, digest)
        if existing is not None:
            moved = _move(entry, IMPORTED)
            results.append({"name": entry.name, "adopted": False, "reason": "already_adopted", "duplicate_of": existing, "moved_to": moved})
            continue

        ref, title = _inbox(ctx, entry, digest)
        id_ = ref.split("/", 1)[1]
        if not ctx.has_queue("inbox"):
            ctx.create(
                type_="ask",
                title=f"What is {title}?",
                fields={"about": [ref], "asked_by": "adopt-inbox"},
                body="Answer with a link to the entity it belongs to, or anything else to leave it in the inbox.\n",
            )
        known[digest] = ref
        adopted += 1
        results.append({"name": entry.name, "adopted": True, "sha256": digest, "id": id_, "moved_to": _move(entry, IMPORTED)})

    return {"adopted": adopted, "results": results}


_PAYLOAD = TypeAdapter(dict[str, object])
_ITEMS = TypeAdapter(list[object])
_ROWS = TypeAdapter(list[dict[str, object]])


def _ref(value: object) -> str:
    raw = value.get("ref", "") if isinstance(value, dict) else value
    return str(raw or "").removeprefix("kay://entity/").removeprefix("[[").removesuffix("]]").split("|", 1)[0].strip()


def apply_answer(ctx: JobCtx, ask: EntityRead, answer: str, *, retry_missing: bool = False) -> str | None:
    text = answer.strip()
    if not (text.startswith("[[") and text.endswith("]]")):
        return None
    try:
        ctx.read(ref=_ref(text))
    except A2KayError:
        if not retry_missing:
            raise
        ctx.update(ref=ask.ref, version=ask.meta.version, fields={"answer": None})
        return "the target is unavailable; answer the ask again"
    about = ask.fields.get("about")
    refs = [_ref(item) for item in _ITEMS.validate_python(about)] if isinstance(about, list) else []
    inbox_ref = next((ref for ref in refs if ref.startswith("inbox/")), None)
    if inbox_ref is None:
        return "the answer names no inbox item"
    inbox = ctx.read(ref=inbox_ref)
    ctx.update(ref=inbox.ref, version=inbox.meta.version, fields={"absorbed_into": text, "status": "absorbed"})
    return None


def old_asks(ctx: JobCtx) -> list[EntityRead]:
    return [ctx.read(ref=row.ref) for row in paged(ctx, type_="ask", where={"asked_by": "adopt-inbox"})]


def apply_answers(ctx: JobCtx) -> None:
    for ask in old_asks(ctx):
        answer = ask.fields.get("answer")
        if not answer:
            continue
        try:
            reason = apply_answer(ctx, ask, str(answer), retry_missing=True)
            if reason is None:
                ctx.delete(ref=ask.ref, version=ask.meta.version)
            else:
                note_unapplied_answer(ctx, ask.ref, reason)
        except A2KayError:
            note_unapplied_answer(ctx, ask.ref, REFUSED_ANSWER)
