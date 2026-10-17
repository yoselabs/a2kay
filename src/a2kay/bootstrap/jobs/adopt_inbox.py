"""adopt-inbox — adopts settled files from the drop directory into quarantine.

The drop-directory ingress (attachment-inbox). A watched folder — backed by
whatever the user already syncs into it: Google Drive, iCloud Drive, Taildrop,
Syncthing, downloaded mail attachments — is the one transport that works
identically local, remote, and mobile, with no protocol involvement at all.

Unlike ``project-attachment`` this job is **interval-only, no triggers**. The
change bus carries only vault entity events, so a directory *outside* the vault
has no event source to be reactive to; the backstop sweep is the whole mechanism.

Per settled file it: skips partial-transfer and placeholder names, waits out a
settle interval (a file still syncing is not yet a file), re-imposes the ingest
guards (``is_file`` / size cap / media-type allowlist) because a synced folder is
an untrusted ingress, content-hash-dedups against what it has already adopted, and
creates a **``capture``** (``subtype: file``, ``source: drop``, ``status: new``,
ontology-v2) carrying the bytes as its attachment, and an **ask** (asks): "What is
<name>?", about the new capture.

Each sweep first applies the asks it created that have been answered: an answer that is
a link (``[[project/7]]``) sets the capture's ``absorbed_into`` and ``status: absorbed``;
any other answer leaves it new, because the owner said so. Then it deletes the ask.

Two things it deliberately does NOT do:

- **Never link to a real entity on its own.** That is both the security hole and the
  wrong-link hazard; the owner answers the ask, and the sweep only applies the answer.
- **Never delete or move the source file.** The folder is *synced*, so consuming a
  file there would propagate the deletion to the user's phone. Idempotence comes
  from the content hash instead, which is also what collapses the sync
  conflict-copies (``report (1).pdf``) that are certain to appear.
"""

from __future__ import annotations

import hashlib
import os
import re
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any

from a2kay.core.typed_errors import A2KayError, ValidationFailedError
from a2kay.services.asks import ASK_KIND
from a2kay.services.files.attachments import (
    _MAX_ATTACHMENT_BYTES,
    _media_type_allowed,
    _resolve_media_type,
)
from a2kay.wire.models import Attach

if TYPE_CHECKING:
    from a2kay.jobsdk import JobCtx


#: The kind an adopted file becomes: an unclassified arrival, triaged by the owner.
CAPTURE_KIND = "capture"
ABSORBED = "absorbed"

__a2kay_job__: dict[str, Any] = {
    "name": "adopt-inbox",
    "kinds": ["capture", "ask"],
    "schedule": "2m",
    "triggers": [],
    "timeout_seconds": 300,
}

# A file whose mtime is newer than this is still being written or synced.
_SETTLE_SECONDS = 30.0

# Partial transfers and cloud placeholders. An `.icloud` file is a stub pointing at
# bytes that have not been downloaded — adopting it would store the stub.
_SKIP_SUFFIXES = (".part", ".tmp", ".crdownload", ".download", ".icloud")


def _name_skip_reason(name: str) -> str | None:
    """Skip verdict from the filename alone: hidden/lock files and partial transfers."""
    if name.startswith((".", "~$")):
        return "hidden_or_lock_file"
    if name.endswith(_SKIP_SUFFIXES):
        return "partial_or_placeholder"
    return None


def _already_adopted(ctx: JobCtx, digest: str) -> bool:
    """Whether a capture with this content hash exists.

    Asked of the index (``sha256`` is a frontmatter key the graph holds), so the job
    needs neither the folder drops live in — that is the kind's ``file_pattern`` — nor a
    markdown parser.
    """
    return bool(ctx.graph.query(type_=CAPTURE_KIND, where={"sha256": digest}, limit=1).items)


#: Who the asks this job creates say asked them; how it finds them again.
_ASKER = "adopt-inbox"

_LINK = re.compile(r"^\[\[[^\]]+\]\]$")


def _ask_about(ctx: JobCtx, id_: str, name: str) -> None:
    ctx.create(
        type_=ASK_KIND,
        title=f"What is {name}?",
        fields={"about": [f"{CAPTURE_KIND}/{id_}"], "asked_by": _ASKER},
        body="Answer with a link to the entity it belongs to, e.g. `[[project/7]]`, or anything else to leave it in the inbox.\n",
    )


def _apply_answers(ctx: JobCtx) -> int:
    """Apply every answered ask this job created, then delete it. Returns how many."""
    applied = 0
    for summary in ctx.graph.query(type_=ASK_KIND, where={"asked_by": _ASKER}, limit=1000).items:
        ask = ctx.read(ref=summary.ref)
        answer = ask.fields.get("answer")
        if not answer:
            continue
        about = _about_capture(ask.fields.get("about"))
        if about is not None and _LINK.match(str(answer).strip()):
            if not _names_an_entity(ctx, str(answer)):
                # A link field would keep a link to nothing as a waiting one, but a capture is
                # absorbed into something that exists: ask the owner again.
                ctx.update(ref=ask.ref, version=ask.meta.version, fields={"answer": None})
                continue
            capture = ctx.read(ref=f"{CAPTURE_KIND}/{about}")
            ctx.update(ref=capture.ref, version=capture.meta.version, fields={"absorbed_into": str(answer).strip(), "status": ABSORBED})
        ctx.delete(ref=summary.ref)
        applied += 1
    return applied


def _names_an_entity(ctx: JobCtx, answer: str) -> bool:
    """Whether the link ``answer`` (``[[project/7]]``, ``[[Acme|the client]]``) names one entity that exists."""
    target = answer.strip().removeprefix("[[").removesuffix("]]").split("|", 1)[0]
    try:
        ctx.read(ref=target)
    except A2KayError:
        return False
    return True


def _capture(ctx: JobCtx, entry: Path, digest: str) -> tuple[str, str]:
    """Create the capture of ``entry``; its ref and title. A second file of one name is titled with its digest too:
    one title, one capture in the inbox (``duplicate_entity``)."""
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
        return ctx.create(type_=CAPTURE_KIND, title=entry.name, fields=fields, attach=attach).ref, entry.name
    except ValidationFailedError as exc:
        if not any(f.get("check") == "duplicate_entity" for f in exc.details.get("findings", [])):
            raise
    title = f"{entry.name} ({digest[:8]})"
    return ctx.create(type_=CAPTURE_KIND, title=title, fields=fields, attach=attach).ref, title


def _about_capture(about: object) -> str | None:
    """The id of the capture an ask is about, from the ``{ref, title}`` values a read returns."""
    for value in about if isinstance(about, list) else []:
        ref = value.get("ref") if isinstance(value, dict) else None
        if isinstance(ref, str) and ref.startswith(f"{CAPTURE_KIND}/"):
            return ref.split("/", 1)[1]
    return None


def _skip_reason(entry: Path, now: float) -> str | None:
    """Why this directory entry is not adoptable yet, or None if it is."""
    by_name = _name_skip_reason(entry.name)
    if by_name is not None:
        return by_name
    if not entry.is_file():
        return "not_a_file"
    stat = entry.stat()
    if now - stat.st_mtime < _SETTLE_SECONDS:
        return "not_settled"
    if stat.st_size > _MAX_ATTACHMENT_BYTES:
        return "too_large"
    if not _media_type_allowed(_resolve_media_type(entry.name, None)):
        return "type_not_allowed"
    return None


def run(ctx: JobCtx, args: dict[str, Any]) -> dict[str, Any]:  # noqa: ARG001 — backstop-only: no triggers, so `args` is always empty
    # Answers first, and whether or not a drop folder is configured: an answered ask
    # outlives the folder it came from.
    applied = _apply_answers(ctx)
    configured = os.environ.get("A2KAY_INBOX_DIR", "").strip()
    if not configured:
        return {"adopted": 0, "applied": applied, "skipped": "no inbox configured"}
    inbox_dir = Path(configured).expanduser()
    if not inbox_dir.is_dir():
        return {"adopted": 0, "applied": applied, "skipped": "no inbox configured"}

    now = time.time()
    known: set[str] = set()  # adopted during THIS sweep, before the index would say so
    results = []
    adopted = 0

    for entry in sorted(inbox_dir.iterdir(), key=lambda p: p.name):
        reason = _skip_reason(entry, now)
        if reason is not None:
            results.append({"name": entry.name, "adopted": False, "reason": reason})
            continue

        digest = hashlib.sha256(entry.read_bytes()).hexdigest()
        if digest in known or _already_adopted(ctx, digest):
            results.append({"name": entry.name, "adopted": False, "reason": "already_adopted"})
            continue

        ref, title = _capture(ctx, entry, digest)
        id_ = ref.split("/", 1)[1]
        _ask_about(ctx, id_, title)
        known.add(digest)
        adopted += 1
        results.append({"name": entry.name, "adopted": True, "sha256": digest, "id": id_})

    return {"adopted": adopted, "applied": applied, "results": results}
