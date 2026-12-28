"""The ontology files: kinds renamed, children inverted into parents, decided_by refreshed."""

from __future__ import annotations

import io
import re
from importlib.resources import files
from typing import TYPE_CHECKING, cast

from any_frontmatter import round_trip_yaml
from atomic_io import atomic_write_text
from ruamel.yaml.comments import CommentedSeq

from a2kay.bootstrap.install import (
    shipped_ontology,
)

if TYPE_CHECKING:
    from pathlib import Path

    from a2kay.core.vault.layout import VaultLayout
    from a2kay_migrations.tally import Tally

from a2kay_migrations.ontology.renames import FIELD_RENAMES, KIND_RENAMES, OLD_FOLDERS

_YAML = round_trip_yaml()


_OLD_KIND_WORDS = re.compile(r"\b(register_item|register)\b")


def migrate_ontology(layout: VaultLayout, tally: Tally) -> None:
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
    _add_new_kernel_kinds(layout, tally)
    docs: dict[Path, dict[str, object]] = {}
    changed: set[Path] = set()
    for path in sorted(p for d in (ontology, layout.aspects_dir) if d.is_dir() for p in d.glob("*.yml")):
        doc = load_doc(path)
        if doc is None:
            continue
        docs[path] = doc
        if _migrate_ontology_doc(doc, tally):
            changed.add(path)
    kinds = {str(doc["name"]): path for path, doc in docs.items() if path.parent == ontology and "name" in doc}
    changed |= _invert_children(docs, kinds, tally)
    changed |= _refresh_decided_by(docs, kinds, tally)
    for path in sorted(changed):
        buf = io.StringIO()
        _YAML.dump(docs[path], buf)
        atomic_write_text(path, buf.getvalue())


def load_doc(path: Path) -> dict[str, object] | None:
    try:
        raw = _YAML.load(path.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001 — a file this cannot read is the loader's finding, not a reason to stop
        return None
    return cast("dict[str, object]", raw) if isinstance(raw, dict) else None


def _migrate_ontology_doc(doc: dict[str, object], tally: Tally) -> bool:
    """The register, list and field-rename steps on one kind document; whether it changed."""
    changed = _retarget_kinds(doc)
    if doc.get("name") == "list":
        changed = _ensure_bundled_field(doc, "list", "item_fields") or changed
    for kind, old, new, prefix in FIELD_RENAMES:
        if doc.get("name") == kind and _rename_declared_field(doc, old, new, prefix):
            tally.renamed_in_ontology.add(old)
            changed = True
    return changed


def _shipped(kind: str) -> Path:
    return cast("Path", files("a2kay.bootstrap") / "plugins" / "kernel" / "ontology" / f"{kind}.yml")


def _add_new_kernel_kinds(layout: VaultLayout, tally: Tally) -> None:
    """Give a kernel vault each kind file the kernel gained since the vault was made (``org``, ``task``, ...).

    A vault that has the file keeps it (``_refresh_shipped_kinds`` brings an unedited copy up to date).
    """
    installed = installed_plugins(layout)
    if "kernel" not in installed:
        return
    for name, source in sorted(shipped_ontology(installed).items()):
        target = layout.ontology_dir / name
        if target.exists():
            continue
        atomic_write_text(target, source.read_text(encoding="utf-8"))
        tally.notes.append(f"added the kind {name.removesuffix('.yml')}, which the kernel plugin now ships")


def installed_plugins(layout: VaultLayout) -> list[str]:
    marker = load_doc(layout.plugin_marker)
    installed = marker.get("installed") if marker else None
    return [str(name) for name in cast("list[object]", installed)] if isinstance(installed, list) else []


def _invert_children(docs: dict[Path, dict[str, object]], kinds: dict[str, Path], tally: Tally) -> set[Path]:
    """Move each ``children:`` map into the ``parents:`` of the kinds it names; the paths of the documents that changed."""
    changed: set[Path] = set()
    for path, doc in sorted(docs.items()):
        declared = doc.get("children")
        if declared is None or path not in kinds.values():
            continue
        parent = str(doc["name"])
        for child in cast("dict[object, object]", declared) if isinstance(declared, dict) else ():
            child_path = kinds.get(KIND_RENAMES.get(str(child), str(child)))
            if child_path is None:
                continue
            held = docs[child_path].get("parents")
            parents = [str(p) for p in cast("list[object]", held)] if isinstance(held, list) else []
            if parent not in parents:
                docs[child_path]["parents"] = _flow([*parents, parent])
                changed.add(child_path)
        del doc["children"]
        changed.add(path)
        tally.children_inverted.add(parent)
    return changed


def _flow(items: list[str]) -> CommentedSeq:
    seq = CommentedSeq(items)
    seq.fa.set_flow_style()
    return seq


#: The values ``decided_by`` allowed before a decision named a person.
_OLD_DECIDED_BY_ENUM = ["owner", "session"]


def _refresh_decided_by(docs: dict[Path, dict[str, object]], kinds: dict[str, Path], tally: Tally) -> set[Path]:
    """Replace the decision's old ``decided_by`` enum with the shipped link to a person; report one the owner edited."""
    path = kinds.get("decision")
    fields = docs[path].get("fields") if path is not None else None
    if path is None or not isinstance(fields, list):
        return set()
    for i, spec in enumerate(cast("list[object]", fields)):
        if not isinstance(spec, dict) or spec.get("name") != "decided_by":
            continue
        written = str(cast("dict[str, object]", spec).get("type", ""))
        if written.startswith("link["):
            return set()
        shipped = load_doc(_shipped("decision"))
        shipped_fields = (shipped or {}).get("fields")
        current = (
            next(
                (f for f in cast("list[dict[str, object]]", shipped_fields) if f.get("name") == "decided_by"),
                None,
            )
            if isinstance(shipped_fields, list)
            else None
        )
        if current is not None and written == "string" and list(spec.get("enum") or ()) == _OLD_DECIDED_BY_ENUM:
            fields[i] = current
            tally.decided_by_refreshed = True
            return {path}
        tally.notes.append(
            "decision.yml declares decided_by in a way of its own, so it was left as it is: "
            "a decision names a person now, `type: link[person]`, required"
        )
    return set()


def _retarget_kinds(doc: dict[str, object]) -> bool:
    """Point every mention of the old kinds in one ontology document at the new ones; whether anything moved."""
    changed = False
    name = doc.get("name")
    if name in KIND_RENAMES:
        doc["name"] = KIND_RENAMES[name]
        changed = True
    for key in ("parents", "aspect_of"):
        values = cast("list[object]", doc.get(key)) if isinstance(doc.get(key), list) else []
        for i, value in enumerate(values):
            if isinstance(value, str) and value in KIND_RENAMES:
                values[i] = KIND_RENAMES[value]
                changed = True
    for key in ("file_pattern", "root_pattern"):
        pattern = doc.get(key)
        if doc.get("name") == "list" and isinstance(pattern, str):
            renamed = pattern
            for old, new in OLD_FOLDERS.items():
                renamed = renamed.replace(f"{old}/", f"{new}/")
            if renamed != pattern:
                doc[key] = renamed
                changed = True
    return _retarget_field_types(doc.get("fields")) or changed


def _retarget_field_types(fields: object) -> bool:
    changed = False
    specs: list[object] = fields if isinstance(fields, list) else []
    for spec in specs:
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


def _ensure_bundled_field(doc: dict[str, object], kind: str, name: str) -> bool:
    """Add the field ``name`` the shipped ``kind`` declares when the vault's copy of the kind lacks it."""
    fields = doc.get("fields")
    if not isinstance(fields, list) or any(isinstance(f, dict) and f.get("name") == name for f in cast("list[object]", fields)):
        return False
    shipped = cast(
        "dict[str, object]",
        _YAML.load((files("a2kay.bootstrap") / "plugins" / "kernel" / "ontology" / f"{kind}.yml").read_text(encoding="utf-8")),
    )
    for spec in cast("list[dict[str, object]]", shipped.get("fields") or []):
        if spec.get("name") == name:
            fields.append(spec)
            return True
    return False


def _rename_declared_field(doc: dict[str, object], old: str, new: str, prefix: str) -> bool:
    for spec in cast("list[object]", doc.get("fields") or []):
        if isinstance(spec, dict) and spec.get("name") == old and str(cast("dict[str, object]", spec).get("type", "")).startswith(prefix):
            spec["name"] = new
            return True
    return False
