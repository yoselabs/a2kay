"""Vault migrations: bring an older vault's own files up to the ontology this a2kay ships.

``a2kay init`` runs :func:`migrate_vault` on a vault that already exists, the way it renames
the pre-plugin marker. Each step is idempotent and reports in a sentence what it changed, so a
second run says nothing. A step edits the vault's files in place and runs no git command: the
owner's history sees an ordinary edit.

The ontology files are edited as YAML documents (comments and order kept, an unchanged file
untouched). Entity files are edited as text, only on the lines a step names, so nothing else in
a hand-written note moves.

Steps:

- ``register`` and ``register_item`` became ``list`` and ``list_item`` (ADR 0042 item 12): the
  kind files, every reference to the kinds, the entities' ``type``, links to them, and the
  ``registers/`` folders.
- A field name has one type across the vault (ADR 0042 item 14): the company's ``relationship``
  (a string) and a project's ``origin`` (a link, where a source's ``origin`` is text) are renamed.
"""

from __future__ import annotations

import io
import re
from dataclasses import dataclass, field
from importlib.resources import files
from typing import TYPE_CHECKING, Any, cast

from any_frontmatter import round_trip_yaml
from atomic_io import atomic_write_text

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

    from a2kay.core.layout import VaultLayout

_YAML = round_trip_yaml()

#: The kinds that were renamed, and what they are now called.
KIND_RENAMES: dict[str, str] = {"register": "list", "register_item": "list_item"}

#: Fields renamed so that one name has one type: (kind, old name, new name, the old type's prefix).
FIELD_RENAMES: tuple[tuple[str, str, str, str], ...] = (
    ("company", "relationship", "relationship_type", "string"),
    ("project", "origin", "origin_party", "link["),
)

_FRONT = re.compile(r"\A(---[ \t]*\r?\n)(.*?)(\r?\n---)", re.DOTALL)
_TYPE_LINE = re.compile(r"^type:[ \t]*['\"]?(?P<kind>[\w.]+)['\"]?[ \t]*$", re.MULTILINE)
_OLD_KIND_WORDS = re.compile(r"\b(register_item|register)\b")
_OLD_LINK = re.compile(r"\[\[(register_item|register)/")
_OLD_BARE_REF = re.compile(r"(?<![\w/\[-])(register_item|register)/(?=[\w-])")
_OLD_FOLDERS = {"registers": "lists", "Registers": "Lists"}


@dataclass
class _Tally:
    """What one run changed, counted so the report is one sentence per step."""

    retyped: int = 0
    relinked: int = 0
    folders: int = 0
    kind_files: int = 0
    renamed_in_entities: dict[str, int] = field(default_factory=dict)
    renamed_in_ontology: set[str] = field(default_factory=set)
    notes: list[str] = field(default_factory=list)


def migrate_vault(layout: VaultLayout, say: Callable[[str], None]) -> None:
    """Run every step on the vault at ``layout``, calling ``say`` with a sentence for each that changed something."""
    tally = _Tally()
    _migrate_ontology(layout, tally)
    renamed = _active_field_renames(layout)
    for path in _entity_files(layout.vault_root):
        _migrate_entity_file(path, renamed, tally)
    _move_register_folders(layout.vault_root, tally)
    if tally.kind_files or tally.retyped or tally.relinked or tally.folders:
        say(
            f"registers became lists: {tally.kind_files} kind file(s), {tally.retyped} entit(ies) retyped, "
            f"{tally.relinked} file(s) with links updated, {tally.folders} folder(s) moved"
        )
    for _kind, old, new, _prefix in FIELD_RENAMES:
        if old in tally.renamed_in_ontology or tally.renamed_in_entities.get(old):
            say(f"renamed the field {old} to {new} ({tally.renamed_in_entities.get(old, 0)} entit(ies)), so a field name has one type")
    for note in tally.notes:
        say(note)


# --- the ontology files ----------------------------------------------------------------


def _migrate_ontology(layout: VaultLayout, tally: _Tally) -> None:
    ontology = layout.ontology_dir
    if not ontology.is_dir():
        return
    for old, new in KIND_RENAMES.items():
        source, target = ontology / f"{old}.yml", ontology / f"{new}.yml"
        if not source.is_file():
            continue
        if target.exists():
            tally.notes.append(f"{source.name} is still there beside {target.name}: remove the old one by hand")
            continue
        source.rename(target)
        tally.kind_files += 1
    folders = [ontology, layout.aspects_dir]
    for path in sorted(p for d in folders if d.is_dir() for p in d.glob("*.yml")):
        _migrate_ontology_file(path, tally)


def _migrate_ontology_file(path: Path, tally: _Tally) -> None:
    try:
        raw = _YAML.load(path.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001 — a file this cannot read is the loader's finding, not a reason to stop
        return
    if not isinstance(raw, dict):
        return
    doc = cast("dict[str, Any]", raw)
    changed = _retarget_kinds(doc)
    if doc.get("name") == "list":
        changed = _ensure_bundled_field(doc, "list", "item_fields") or changed
    for kind, old, new, prefix in FIELD_RENAMES:
        if doc.get("name") == kind and _rename_declared_field(doc, old, new, prefix):
            tally.renamed_in_ontology.add(old)
            changed = True
    if not changed:
        return
    buf = io.StringIO()
    _YAML.dump(doc, buf)
    atomic_write_text(path, buf.getvalue())


def _retarget_kinds(doc: dict[str, Any]) -> bool:
    """Point every mention of the old kinds in one ontology document at the new ones; whether anything moved."""
    changed = False
    name = doc.get("name")
    if name in KIND_RENAMES:
        doc["name"] = KIND_RENAMES[name]
        changed = True
    for key in ("parents", "aspect_of"):
        values = cast("list[Any]", doc.get(key)) if isinstance(doc.get(key), list) else []
        for i, value in enumerate(values):
            if isinstance(value, str) and value in KIND_RENAMES:
                values[i] = KIND_RENAMES[value]
                changed = True
    for key in ("file_pattern", "root_pattern"):
        pattern = doc.get(key)
        if doc.get("name") == "list" and isinstance(pattern, str):
            renamed = pattern
            for old, new in _OLD_FOLDERS.items():
                renamed = renamed.replace(f"{old}/", f"{new}/")
            if renamed != pattern:
                doc[key] = renamed
                changed = True
    return _retarget_field_types(doc.get("fields")) or changed


def _retarget_field_types(fields: object) -> bool:
    changed = False
    for spec in fields if isinstance(fields, list) else ():
        if not isinstance(spec, dict):
            continue
        written = spec.get("type")
        if isinstance(written, str):
            moved = _OLD_KIND_WORDS.sub(lambda m: KIND_RENAMES[m.group(1)], written)
            if moved != written:
                spec["type"] = moved
                changed = True
        changed = _retarget_field_types(spec.get("fields")) or changed
    return changed


def _ensure_bundled_field(doc: dict[str, Any], kind: str, name: str) -> bool:
    """Add the field ``name`` the shipped ``kind`` declares when the vault's copy of the kind lacks it."""
    fields = doc.get("fields")
    if not isinstance(fields, list) or any(isinstance(f, dict) and f.get("name") == name for f in fields):
        return False
    shipped = cast(
        "dict[str, Any]",
        _YAML.load((files("a2kay.bootstrap") / "plugins" / "kernel" / "ontology" / f"{kind}.yml").read_text(encoding="utf-8")),
    )
    for spec in cast("list[dict[str, Any]]", shipped.get("fields") or []):
        if spec.get("name") == name:
            fields.append(spec)
            return True
    return False


def _rename_declared_field(doc: dict[str, Any], old: str, new: str, prefix: str) -> bool:
    for spec in cast("list[Any]", doc.get("fields") or []):
        if isinstance(spec, dict) and spec.get("name") == old and str(cast("dict[str, Any]", spec).get("type", "")).startswith(prefix):
            spec["name"] = new
            return True
    return False


def _active_field_renames(layout: VaultLayout) -> dict[str, tuple[str, str]]:
    """The field renames that entities follow: a kind's ontology file declares the new name, so its entities still hold the old one."""
    active: dict[str, tuple[str, str]] = {}
    for kind, old, new, _prefix in FIELD_RENAMES:
        path = layout.ontology_dir / f"{kind}.yml"
        if path.is_file() and re.search(rf"^\s*-?\s*name:\s*{new}\s*$", path.read_text(encoding="utf-8"), re.MULTILINE):
            active[kind] = (old, new)
    return active


# --- the entity files ------------------------------------------------------------------


def _entity_files(vault_root: Path) -> list[Path]:
    """Every markdown file outside a dot-folder (``.a2kay``, ``.git``): what a note or an entity can be."""
    return sorted(p for p in vault_root.rglob("*.md") if not any(part.startswith(".") for part in p.relative_to(vault_root).parts))


def _migrate_entity_file(path: Path, renamed: dict[str, tuple[str, str]], tally: _Tally) -> None:
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return
    if "register" not in text and not renamed:
        return
    match = _FRONT.match(text)
    front, rest = (match.group(2), text[match.end() :]) if match else ("", text)
    head, tail = (match.group(1), match.group(3)) if match else ("", "")
    kind_match = _TYPE_LINE.search(front)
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
    if (new_front, new_rest) != (front, rest):
        atomic_write_text(path, f"{head}{new_front}{tail}{new_rest}" if match else new_rest)


def _new_link(match: re.Match[str]) -> str:
    return f"[[{KIND_RENAMES[match.group(1)]}/"


def _new_ref(match: re.Match[str]) -> str:
    return f"{KIND_RENAMES[match.group(1)]}/"


def _move_register_folders(vault_root: Path, tally: _Tally) -> None:
    """Rename each ``registers/<slug>`` folder that holds a list to ``lists/<slug>``, with everything in it."""
    for readme in sorted(vault_root.rglob("README.md")):
        rel = readme.relative_to(vault_root).parts
        if any(part.startswith(".") for part in rel) or len(rel) < 3 or rel[-3] not in _OLD_FOLDERS:
            continue
        folder = readme.parent
        held = _TYPE_LINE.search(readme.read_text(encoding="utf-8"))
        if held is None or held.group("kind") != "list":
            continue
        target_parent = folder.parent.with_name(_OLD_FOLDERS[folder.parent.name])
        target = target_parent / folder.name
        if target.exists():
            tally.notes.append(f"left {folder.relative_to(vault_root)}: {target.relative_to(vault_root)} exists; merge them by hand")
            continue
        target_parent.mkdir(exist_ok=True)
        folder.rename(target)
        tally.folders += 1
        if not any(folder.parent.iterdir()):
            folder.parent.rmdir()
