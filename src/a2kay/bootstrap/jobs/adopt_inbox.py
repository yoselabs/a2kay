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
creates a **quarantined ``dropped_file`` entity** (``status: unlinked``) carrying the
bytes as its attachment.

Two things it deliberately does NOT do:

- **Never auto-link to a real entity.** That is both the security hole and the
  wrong-link hazard; classification stays conversational (the agent asks, the user
  answers). ``intro`` and ``validate_vault`` nag on unlinked so the drop folder
  cannot silently rot into a second forgotten inbox.
- **Never delete or move the source file.** The folder is *synced*, so consuming a
  file there would propagate the deletion to the user's phone. Idempotence comes
  from the content hash instead, which is also what collapses the sync
  conflict-copies (``report (1).pdf``) that are certain to appear.
"""

from __future__ import annotations

import hashlib
import os
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any

from a2kay.core.slug import slugify
from a2kay.services.files.attachments import (
    _MAX_ATTACHMENT_BYTES,
    _media_type_allowed,
    _resolve_media_type,
)
from a2kay.services.files.dropped import DROPPED_KIND

if TYPE_CHECKING:
    from a2kay.services.jobs.ctx import JobCtx


__a2kay_job__: dict[str, Any] = {
    "name": "adopt-inbox",
    "kinds": ["dropped_file"],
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
    """Whether a ``dropped_file`` with this content hash exists.

    Asked of the index (``sha256`` is a frontmatter key the graph holds), so the job
    needs neither the folder drops live in — that is the kind's ``file_pattern`` — nor a
    markdown parser.
    """
    return bool(ctx.graph.query(type_=DROPPED_KIND, where={"sha256": digest}, limit=1).items)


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
    configured = os.environ.get("A2KAY_INBOX_DIR", "").strip()
    if not configured:
        return {"adopted": 0, "skipped": "no inbox configured"}
    inbox_dir = Path(configured).expanduser()
    if not inbox_dir.is_dir():
        return {"adopted": 0, "skipped": "no inbox configured"}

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

        # Slug carries the digest so it is stable across sweeps and cannot collide
        # with a different file that happens to share a name.
        slug = f"{digest[:12]}-{slugify(Path(entry.name).stem, fallback='file')}"
        ctx.create(
            type_=DROPPED_KIND,
            slug=slug,
            frontmatter={
                "title": entry.name,
                "status": "unlinked",
                "sha256": digest,
                "origin_path": str(entry),
                "adopted_at": datetime.now(UTC).isoformat(),
            },
            file_path=str(entry),
            attachment_name=entry.name,
            attachment_role="source",
        )
        known.add(digest)
        adopted += 1
        results.append({"name": entry.name, "adopted": True, "sha256": digest, "slug": slug})

    return {"adopted": adopted, "results": results}
