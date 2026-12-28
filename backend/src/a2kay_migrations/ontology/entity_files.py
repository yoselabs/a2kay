"""The entity files: a retired kind's type and links rewritten as text, only on the lines a step names."""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

from atomic_io import atomic_write_text

if TYPE_CHECKING:
    from pathlib import Path

    from a2kay.core.vault.layout import VaultLayout
    from a2kay_migrations.tally import Tally

from a2kay_migrations.ontology.renames import FIELD_RENAMES, KIND_RENAMES, OLD_FOLDERS

FRONT = re.compile(r"\A(---[ \t]*\r?\n)(.*?)(\r?\n---)", re.DOTALL)
TYPE_LINE = re.compile(r"^type:[ \t]*['\"]?(?P<kind>[\w.]+)['\"]?[ \t]*$", re.MULTILINE)


_OLD_LINK = re.compile(r"\[\[(register_item|register)/")
_OLD_BARE_REF = re.compile(r"(?<![\w/\[-])(register_item|register)/(?=[\w-])")


def active_field_renames(layout: VaultLayout) -> dict[str, tuple[str, str]]:
    """The field renames that entities follow: a kind's ontology file declares the new name, so its entities still hold the old one."""
    active: dict[str, tuple[str, str]] = {}
    for kind, old, new, _prefix in FIELD_RENAMES:
        path = layout.ontology_dir / f"{kind}.yml"
        if path.is_file() and re.search(rf"^\s*-?\s*name:\s*{new}\s*$", path.read_text(encoding="utf-8"), re.MULTILINE):
            active[kind] = (old, new)
    return active


# --- the entity files ------------------------------------------------------------------


def entity_files(vault_root: Path) -> list[Path]:
    """Every markdown file outside a dot-folder (``.a2kay``, ``.git``): what a note or an entity can be."""
    return sorted(p for p in vault_root.rglob("*.md") if not any(part.startswith(".") for part in p.relative_to(vault_root).parts))


def migrate_entity_file(path: Path, renamed: dict[str, tuple[str, str]], tally: Tally) -> None:
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return
    if "register" not in text and not renamed and "decision" not in text:
        return
    match = FRONT.match(text)
    front, rest = (match.group(2), text[match.end() :]) if match else ("", text)
    head, tail = (match.group(1), match.group(3)) if match else ("", "")
    kind_match = TYPE_LINE.search(front)
    kind = kind_match.group("kind") if kind_match else None

    new_front = front
    if kind in KIND_RENAMES and kind_match is not None:
        new_front = front[: kind_match.start("kind")] + KIND_RENAMES[kind] + front[kind_match.end("kind") :]
        tally.retyped += 1
    linked_front = _OLD_LINK.sub(_new_link, _OLD_BARE_REF.sub(_new_ref, new_front))
    linked_rest = _OLD_LINK.sub(_new_link, rest)
    if linked_front != new_front or linked_rest != rest:
        tally.relinked += 1
    new_front, new_rest = linked_front, linked_rest
    if kind in renamed:
        old, new = renamed[kind]
        swapped = re.sub(rf"^{re.escape(old)}:(?=[ \t]*\S)", f"{new}:", new_front, count=1, flags=re.MULTILINE)
        if swapped != new_front:
            new_front = swapped
            tally.renamed_in_entities[old] = tally.renamed_in_entities.get(old, 0) + 1
    if kind == "decision":
        _note_decider(path, new_front, tally)
    if (new_front, new_rest) != (front, rest):
        atomic_write_text(path, f"{head}{new_front}{tail}{new_rest}" if match else new_rest)


_DECIDED_BY = re.compile(r"^decided_by:[ \t]*(?P<value>[^\n]*?)[ \t]*$", re.MULTILINE)


def _note_decider(path: Path, front: str, tally: Tally) -> None:
    """Sort a decision by who made it: the owner (to be linked), or no one yet (to be reviewed)."""
    found = _DECIDED_BY.search(front)
    value = str(found.group("value")).strip("'\"[] ").lower() if found else ""
    if value == "owner":
        tally.owner_decisions.append(path)
    elif value in {"", "session"}:
        tally.to_review.append(str(path))


def _new_link(match: re.Match[str]) -> str:
    return f"[[{KIND_RENAMES[match.group(1)]}/"


def _new_ref(match: re.Match[str]) -> str:
    return f"{KIND_RENAMES[match.group(1)]}/"


def move_register_folders(vault_root: Path, tally: Tally) -> None:
    """Rename each ``registers/<slug>`` folder that holds a list to ``lists/<slug>``, with everything in it."""
    for readme in sorted(vault_root.rglob("README.md")):
        rel = readme.relative_to(vault_root).parts
        if any(part.startswith(".") for part in rel) or len(rel) < 3 or rel[-3] not in OLD_FOLDERS:
            continue
        folder = readme.parent
        held = TYPE_LINE.search(readme.read_text(encoding="utf-8"))
        if held is None or held.group("kind") != "list":
            continue
        target_parent = folder.parent.with_name(OLD_FOLDERS[folder.parent.name])
        target = target_parent / folder.name
        if target.exists():
            tally.notes.append(f"left {folder.relative_to(vault_root)}: {target.relative_to(vault_root)} exists; merge them by hand")
            continue
        target_parent.mkdir(exist_ok=True)
        folder.rename(target)
        tally.folders += 1
        if not any(folder.parent.iterdir()):
            folder.parent.rmdir()
