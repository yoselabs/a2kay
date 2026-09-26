"""Files adopted from the drop folder that still need classifying (ADR 0037).

The drop-folder sweep (``adopt-inbox``) turns each settled file into a ``dropped_file``
entity with ``status: unlinked`` and deliberately never links it to a real one. Two
surfaces nag about what is still unlinked, so the drop folder cannot rot into a second
forgotten inbox:

* ``meta.intro``'s ``inbox`` section — the prompt;
* ``graph.validate_vault``'s ``unlinked_inbox`` findings — the check.

They share this so they can never disagree. The index enumerates the unlinked drops
(``status`` is a frontmatter key the graph already holds), and the file storage reads
each one for the fields a triage line shows. No folder is spelled here: where drops
live is the kind's ``file_pattern``, and a vault without the kind reports nothing.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol

from a2kay.services.files.walk import read_entity

if TYPE_CHECKING:
    from collections.abc import Mapping
    from pathlib import Path

    from a2kay.core.schema import EntityType
    from a2kay.services.graph_store import Node

#: The quarantine kind a dropped file becomes (ADR 0037; formerly ``inbox_file``).
DROPPED_KIND = "dropped_file"
UNLINKED = "unlinked"

#: More than any drop folder holds unread; a triage list is read by a person.
_SCAN_LIMIT = 10_000


class _NodeQuery(Protocol):
    def query_nodes(self, *, type_: str | None = ..., where: dict[str, str] | None = ..., limit: int) -> list[Node]: ...


@dataclass(frozen=True)
class UnlinkedDrop:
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


def unlinked_drops(vault: Path, graph: _NodeQuery, schemas: Mapping[str, EntityType]) -> list[UnlinkedDrop]:
    """Every adopted file still awaiting triage, oldest-first by adoption.

    ``[]`` when the vault does not register ``dropped_file`` — the drop folder is an
    optional feature — or has never adopted anything.
    """
    if DROPPED_KIND not in schemas:
        return []
    found: list[UnlinkedDrop] = []
    for node in graph.query_nodes(type_=DROPPED_KIND, where={"status": UNLINKED}, limit=_SCAN_LIMIT):
        entity = read_entity(vault, node.path, schemas) if node.path else None
        if entity is None:
            continue  # an unreadable file is a vault-remediation concern, not a triage one
        fm = entity.frontmatter
        attachments = fm.get("attachments") or []
        first = attachments[0] if attachments and isinstance(attachments[0], dict) else {}
        found.append(
            UnlinkedDrop(
                id=entity.id,
                title=str(fm.get("title") or entity.id),
                path=node.path or "",
                media_type=first.get("media_type"),
                adopted_at=str(fm["adopted_at"]) if fm.get("adopted_at") else None,
                origin_path=str(fm["origin_path"]) if fm.get("origin_path") else None,
            ),
        )
    found.sort(key=lambda f: (f.adopted_at or "", f.id))
    return found


__all__ = ["DROPPED_KIND", "UNLINKED", "UnlinkedDrop", "unlinked_drops"]
