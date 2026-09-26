"""Unlinked inbox files — the shared scan behind both triage surfaces.

The drop-directory adopt sweep (attachment-inbox) creates quarantined
``inbox_file`` entities with ``status: unlinked`` and deliberately never links
them to a real entity. Two surfaces nag on what is still unlinked, so the drop
folder cannot silently rot into a second forgotten inbox:

* ``meta.intro``'s ``inbox`` section — the prompt ("3 new files arrived since we
  last talked; want to categorize them?").
* ``graph.validate_vault``'s ``unlinked_inbox`` findings — the check, so the
  condition is verifiable and not merely surfaced.

They share this scan so the two can never disagree about what counts as unlinked.
It reads frontmatter off disk rather than the graph because ``status`` is entity
data, and the set is inbox-sized by construction.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from a2kay.core import frontmatter_io

if TYPE_CHECKING:
    from pathlib import Path

INBOX_KIND = "inbox_file"
UNLINKED = "unlinked"

#: Where adopted inbox files land, as the `inbox_file` kind declares it
#: (`Inbox/files/{slug}.md`). This module is `core` and cannot import a service, so it
#: carries the declared default; `a2kay.services.files.placement.inbox_dir_path` derives
#: the same answer from the kind's own `file_pattern` for callers that hold the schemas.
#: One spelling, two readers — not two spellings.
INBOX_DIR = "Inbox/files"
_INBOX_SUBDIR = tuple(INBOX_DIR.split("/"))


@dataclass(frozen=True)
class UnlinkedInboxFile:
    """One adopted-but-unclassified file."""

    id: str
    title: str
    path: str
    media_type: str | None = None
    adopted_at: str | None = None
    # The absolute path this file was adopted from in the drop folder (the sweep records
    # it, never deletes the source). Surfaced as the owner's receipt — what to clear from
    # the folder. Null for adoptions that predate the field.
    origin_path: str | None = None


def unlinked_inbox_files(vault_root: Path) -> list[UnlinkedInboxFile]:
    """Every adopted inbox file still awaiting triage, oldest-first by adoption.

    Returns ``[]`` when the vault has no inbox directory at all, which is the
    normal state for a vault whose owner never configured a drop folder.
    """
    inbox_dir = vault_root.joinpath(*_INBOX_SUBDIR)
    if not inbox_dir.is_dir():
        return []

    found: list[UnlinkedInboxFile] = []
    for md in sorted(inbox_dir.glob("*.md")):
        try:
            fm = frontmatter_io.read(md).frontmatter
        except (OSError, ValueError):
            continue  # an unreadable file is a vault-remediation concern, not a triage one
        if str(fm.get("status") or "") != UNLINKED:
            continue
        attachments = fm.get("attachments") or []
        first = attachments[0] if attachments and isinstance(attachments[0], dict) else {}
        found.append(
            UnlinkedInboxFile(
                id=str(fm.get("id") or md.stem),
                title=str(fm.get("title") or md.stem),
                path=str(md.relative_to(vault_root)),
                media_type=first.get("media_type"),
                adopted_at=str(fm["adopted_at"]) if fm.get("adopted_at") else None,
                origin_path=str(fm["origin_path"]) if fm.get("origin_path") else None,
            ),
        )
    found.sort(key=lambda f: (f.adopted_at or "", f.id))
    return found


__all__ = ["INBOX_KIND", "UNLINKED", "UnlinkedInboxFile", "unlinked_inbox_files"]
