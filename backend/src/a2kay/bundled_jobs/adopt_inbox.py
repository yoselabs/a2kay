from __future__ import annotations

import hashlib
import os
import re
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING

from a2kay.core.typed_errors import A2KayError, ValidationFailedError
from a2kay.services.asks import ASK_KIND
from a2kay.vaultfiles.attachments import (
    _MAX_ATTACHMENT_BYTES,
    _media_type_allowed,
    _resolve_media_type,
)
from a2kay.wire.models import Attach

if TYPE_CHECKING:
    from a2kay.jobsdk import JobCtx


INBOX_KIND = "inbox"
ABSORBED = "absorbed"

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


_ASKER = "adopt-inbox"

_LINK = re.compile(r"^\[\[[^\]]+\]\]$")


def _ask_about(ctx: JobCtx, id_: str, name: str) -> None:
    ctx.create(
        type_=ASK_KIND,
        title=f"What is {name}?",
        fields={"about": [f"{INBOX_KIND}/{id_}"], "asked_by": _ASKER},
        body="Answer with a link to the entity it belongs to, e.g. `[[project/7]]`, or anything else to leave it in the inbox.\n",
    )


def _apply_answers(ctx: JobCtx) -> int:
    applied = 0
    for summary in ctx.graph.query(type_=ASK_KIND, where={"asked_by": _ASKER}, limit=1000).items:
        ask = ctx.read(ref=summary.ref)
        answer = ask.fields.get("answer")
        if not answer:
            continue
        about = _about_inbox(ask.fields.get("about"))
        if about is not None and _LINK.match(str(answer).strip()):
            if not _names_an_entity(ctx, str(answer)):
                ctx.update(ref=ask.ref, version=ask.meta.version, fields={"answer": None})
                continue
            inbox = ctx.read(ref=f"{INBOX_KIND}/{about}")
            ctx.update(ref=inbox.ref, version=inbox.meta.version, fields={"absorbed_into": str(answer).strip(), "status": ABSORBED})
        ctx.delete(ref=summary.ref)
        applied += 1
    return applied


def _names_an_entity(ctx: JobCtx, answer: str) -> bool:
    target = answer.strip().removeprefix("[[").removesuffix("]]").split("|", 1)[0]
    try:
        ctx.read(ref=target)
    except A2KayError:
        return False
    return True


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


def _about_inbox(about: object) -> str | None:
    values: list[object] = about if isinstance(about, list) else []
    for value in values:
        ref = value.get("ref") if isinstance(value, dict) else None
        if isinstance(ref, str) and ref.startswith(f"{INBOX_KIND}/"):
            return ref.split("/", 1)[1]
    return None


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
    applied = _apply_answers(ctx)
    configured = os.environ.get("A2KAY_INBOX_DIR", "").strip()
    if not configured:
        return {"adopted": 0, "applied": applied, "skipped": "no inbox configured"}
    inbox_dir = Path(configured).expanduser()
    if not inbox_dir.is_dir():
        return {"adopted": 0, "applied": applied, "skipped": "no inbox configured"}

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
        _ask_about(ctx, id_, title)
        known[digest] = ref
        adopted += 1
        results.append({"name": entry.name, "adopted": True, "sha256": digest, "id": id_, "moved_to": _move(entry, IMPORTED)})

    return {"adopted": adopted, "applied": applied, "results": results}
