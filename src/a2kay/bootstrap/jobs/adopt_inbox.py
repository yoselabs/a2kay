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
creates a **quarantined ``inbox_file`` entity** (``status: unlinked``) carrying the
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

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from a2kay.services.jobs.ctx import JobCtx


__a2kay_job__: dict[str, Any] = {
    "name": "adopt-inbox",
    "schedule": "2m",
    "triggers": [],
    "timeout_seconds": 300,
}

# A file whose mtime is newer than this is still being written or synced.
_SETTLE_SECONDS = 30.0

# Partial transfers and cloud placeholders. An `.icloud` file is a stub pointing at
# bytes that have not been downloaded — adopting it would store the stub.
_SKIP_SUFFIXES = (".part", ".tmp", ".crdownload", ".download", ".icloud")

_SLUG_MAX = 48


def _slugify(text: str) -> str:
    """Lowercase, punctuation-collapsed slug fragment; never empty."""
    import re  # noqa: PLC0415 — kept local to the sandboxed job

    slug = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:_SLUG_MAX].strip("-")
    return slug or "file"


def _name_skip_reason(name: str) -> str | None:
    """Skip verdict from the filename alone: hidden/lock files and partial transfers."""
    if name.startswith((".", "~$")):
        return "hidden_or_lock_file"
    if name.endswith(_SKIP_SUFFIXES):
        return "partial_or_placeholder"
    return None


def run(ctx: JobCtx, args: dict[str, Any]) -> dict[str, Any]:  # noqa: ARG001 — backstop-only: no triggers, so `args` is always empty
    import hashlib  # noqa: PLC0415 — kept local to the sandboxed job
    import os  # noqa: PLC0415
    import time  # noqa: PLC0415
    from datetime import UTC, datetime  # noqa: PLC0415
    from pathlib import Path  # noqa: PLC0415

    from a2kay.core import frontmatter_io  # noqa: PLC0415
    from a2kay.routers._entity_attachments import (  # noqa: PLC0415
        _MAX_ATTACHMENT_BYTES,
        _media_type_allowed,
        _resolve_media_type,
    )

    configured = os.environ.get("A2KAY_INBOX_DIR", "").strip()
    if not configured:
        return {"adopted": 0, "skipped": "no inbox configured"}
    inbox_dir = Path(configured).expanduser()
    if not inbox_dir.is_dir():
        return {"adopted": 0, "skipped": "no inbox configured"}

    vault_root = Path(os.environ.get("A2KAY_VAULT", "."))

    def _known_hashes() -> set[str]:
        """Content hashes of every inbox_file already adopted.

        Read straight off disk rather than via ``ctx.list`` + N reads: the summary
        the list verb returns carries no ``sha256``, and at inbox scale a glob is
        both cheaper and simpler.
        """
        seen = set()
        for md in (vault_root / "Inbox" / "files").glob("*.md"):
            try:
                digest = frontmatter_io.read(md).frontmatter.get("sha256")
            except (OSError, ValueError):
                continue
            if digest:
                seen.add(str(digest))
        return seen

    def _skip_reason(entry: Path, now: float) -> str | None:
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

    now = time.time()
    known = _known_hashes()
    results = []
    adopted = 0

    for entry in sorted(inbox_dir.iterdir(), key=lambda p: p.name):
        reason = _skip_reason(entry, now)
        if reason is not None:
            results.append({"name": entry.name, "adopted": False, "reason": reason})
            continue

        digest = hashlib.sha256(entry.read_bytes()).hexdigest()
        if digest in known:
            results.append({"name": entry.name, "adopted": False, "reason": "already_adopted"})
            continue

        # Slug carries the digest so it is stable across sweeps and cannot collide
        # with a different file that happens to share a name.
        slug = f"{digest[:12]}-{_slugify(Path(entry.name).stem)}"
        ctx.create(
            type_="inbox_file",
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
