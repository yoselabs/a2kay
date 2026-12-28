"""Resolve a conversation's ``me`` speaker without guessing (ADR 0076, vault format 9).

Only empty assignments on an existing ``me`` label are filled. Other tracks and held
assignments stay as authored; each still-unmatched label is named in the report, except machine labels (``S1``, ``others``).
"""

from __future__ import annotations

from typing import TYPE_CHECKING, cast

from any_frontmatter import FrontmatterError, read, write
from lean_wire import is_empty

from a2kay.core.schema import is_machine_label
from a2kay_migrations.kind_rename import listed, notes
from a2kay_migrations.owner_names import owner_person

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

    from a2kay.core.vault.layout import VaultLayout


def migrate_speakers(layout: VaultLayout, say: Callable[[str], None]) -> None:
    """Fill unassigned ``me`` speakers with the unique owner person, and report the unresolved labels."""
    owner = owner_person(layout)
    linked = 0
    files: list[Path] = []
    for path in notes(layout.vault_root):
        try:
            doc = read(path)
        except (OSError, UnicodeDecodeError, FrontmatterError):
            continue
        held = doc.frontmatter
        items = held.get("speakers")
        if held.get("type") != "conversation" or not isinstance(items, list):
            continue
        changed, unresolved = _fill_me(cast("list[object]", items), owner)
        if changed:
            write(path, doc)
            linked += changed
            files.append(path)
        if unresolved:
            reason = "; owner is not a single person named by Profile/me" if "me" in unresolved else ""
            say(
                f"{path.relative_to(layout.vault_root).as_posix()}: unmatched speakers: {', '.join(unresolved)}{reason}; "
                "set speakers[].person to a person link ([[person/id]])"
            )
    if linked:
        say(f"linked {linked} me speaker(s) to {owner}: {listed(layout.vault_root, files)}")


def _fill_me(items: list[object], owner: str | None) -> tuple[int, list[str]]:
    """Assign existing, empty ``me`` rows; return how many changed and every label still unmatched."""
    linked = 0
    unresolved: list[str] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        row = cast("dict[str, object]", item)
        if not row.get("label") or not is_empty(row.get("person")):
            continue
        if is_machine_label(str(row["label"])):
            continue
        if row["label"] == "me" and owner is not None:
            row["person"] = f"[[{owner}]]"
            linked += 1
        else:
            unresolved.append(str(row["label"]))
    return linked, unresolved
