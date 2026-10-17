"""The kernel kinds renamed (ADR 0053, vault format 2): a step of ``a2kay migrate``.

Six kernel kinds took plain names a cold agent reads right: ``signal`` is ``observation``, ``claim``
``assessment``, ``probe`` ``experiment``, ``artifact`` ``doc``, ``capture`` ``inbox`` and ``company``
``org``. The step converts a vault in one idempotent pass, and says in a sentence what it changed:

- **Kind files.** ``.a2kay/ontology/<old>.yml`` becomes ``<new>.yml``. A copy the vault never edited (the
  shipped-kind ledger says so) is replaced by the shipped file; an edited one is renamed and retargeted
  (its ``name``, its patterns' folders, ``parents``, ``aspect_of`` and every ``link[...]``), and the shipped-kind
  step after this one reports where it still differs. Every other kind file and aspect the vault edited has its
  mentions of the old kinds retargeted; an unedited one is refreshed from the shipped file by that later step.
- **Folders.** Each folder an old pattern named moves with everything in it (attachments included) to the new
  pattern's folder: ``signals/`` -> ``observations/``, ``claims/`` -> ``assessments/``, ``probes/`` ->
  ``experiments/`` and ``artifacts/`` -> ``docs/`` under a parent; ``Claims/`` -> ``Assessments/`` and
  ``Companies/`` -> ``Orgs/`` at the top. Only a folder that holds an entity of the kind moves. ``Docs/`` and
  ``Inbox/`` keep their names.
- **Entities.** Each note's ``type:``, every link anchor (``[[signal/x|...]]`` -> ``[[observation/x|...]]``,
  ``kay://entity/signal/x``) in its frontmatter and body, and a bare ``signal/x`` ref in its frontmatter. Labels,
  aliases and field names are left as written: a field such as a call's ``companies`` keeps its name.
- **The vault's own records.** The retired-ids ledger's keys (merged when both names are there), the validation
  baseline's paths and the refs in ``.a2kay/config.yml``.
"""

from __future__ import annotations

import io
import json
import os
import re
import shutil
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any, cast

from any_frontmatter import round_trip_yaml
from atomic_io import atomic_write_text

from a2kay.bootstrap.install import kind_digest, read_ledger, shipped_ontology
from a2kay.core.vault_config import config_path

if TYPE_CHECKING:
    from collections.abc import Callable

    from a2kay.core.layout import VaultLayout

#: The kernel kinds that were renamed, and what they are called now.
KERNEL_KIND_RENAMES: dict[str, str] = {
    "signal": "observation",
    "claim": "assessment",
    "probe": "experiment",
    "artifact": "doc",
    "capture": "inbox",
    "company": "org",
}
#: A folder an old pattern named under a parent, the kind it held, and its new name.
NESTED_FOLDERS: dict[str, tuple[str, str]] = {
    "signals": ("signal", "observations"),
    "claims": ("claim", "assessments"),
    "probes": ("probe", "experiments"),
    "artifacts": ("artifact", "docs"),
}
#: A folder an old pattern named at the vault's top, the kind it held, and its new name.
ROOT_FOLDERS: dict[str, tuple[str, str]] = {
    "Claims": ("claim", "Assessments"),
    "Companies": ("company", "Orgs"),
}

_OLD = "|".join(KERNEL_KIND_RENAMES)
_YAML = round_trip_yaml()
_FRONT = re.compile(r"\A(---[ \t]*\r?\n)(.*?)(\r?\n---)", re.DOTALL)
_TYPE_LINE = re.compile(rf"^(type:[ \t]*['\"]?)({_OLD})(['\"]?[ \t]*)$", re.MULTILINE)
_ANY_TYPE = re.compile(r"^type:[ \t]*['\"]?(?P<kind>[\w.]+)['\"]?[ \t]*$", re.MULTILINE)
_ANCHOR = re.compile(rf"(\[\[|kay://entity/)({_OLD})/")
_BARE_REF = re.compile(rf"(?<![\w/\[.-])({_OLD})/(?=[\w-])")
_KIND_WORD = re.compile(rf"\b({_OLD})\b")
_ASK_PAYLOAD_CLAIM = re.compile(r"^([ \t]+)claim:", re.MULTILINE)


@dataclass
class _Tally:
    kind_files: list[str] = field(default_factory=list)
    retargeted: set[str] = field(default_factory=set)
    folders: int = 0
    files_moved: int = 0
    retyped: int = 0
    relinked: int = 0
    records: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    moved: dict[str, str] = field(default_factory=dict)


def rename_kernel_kinds(layout: VaultLayout, say: Callable[[str], None]) -> None:
    """Convert the vault at ``layout`` to the renamed kernel kinds, saying what changed; a second run says nothing."""
    tally = _Tally()
    _rename_kind_files(layout, tally)
    _move_folders(layout.vault_root, tally)
    for path in _notes(layout.vault_root):
        _rewrite_note(path, tally)
    _rewrite_records(layout, tally)
    if tally.kind_files:
        say(f"kernel kinds renamed (ADR 0053): {', '.join(tally.kind_files)}")
    if tally.retargeted:
        say(f"retargeted the renamed kinds in {', '.join(sorted(tally.retargeted))}")
    if tally.folders:
        say(f"moved {tally.folders} folder(s) holding {tally.files_moved} file(s) to the renamed kinds' folders")
    if tally.retyped or tally.relinked:
        say(f"renamed kinds in notes: {tally.retyped} entit(ies) retyped, {tally.relinked} file(s) with links updated")
    for record in tally.records:
        say(f"renamed kinds in {record}")
    for note in tally.notes:
        say(note)


# --- the kind files ------------------------------------------------------------------------


def _rename_kind_files(layout: VaultLayout, tally: _Tally) -> None:
    ontology = layout.ontology_dir
    if not ontology.is_dir():
        return
    shipped = shipped_ontology(_installed(layout))
    ledger = read_ledger(layout)
    for old, new in KERNEL_KIND_RENAMES.items():
        source, target = ontology / f"{old}.yml", ontology / f"{new}.yml"
        if not source.is_file():
            continue
        if target.exists():
            tally.notes.append(f"ontology/{source.name} is still there beside {target.name}: merge them by hand, then remove the old one")
            continue
        unedited = (digest := kind_digest(source)) is not None and ledger.get(source.name) == digest
        if unedited and target.name in shipped:
            atomic_write_text(target, shipped[target.name].read_text(encoding="utf-8"))
            source.unlink()
        else:
            source.rename(target)
            doc = _load(target)
            if doc is not None and _retarget(doc):
                _dump(target, doc)
        tally.kind_files.append(f"{old} -> {new}")
    _drop_ledger_keys(layout)
    for folder in (ontology, layout.aspects_dir):
        for path in sorted(folder.glob("*.yml")) if folder.is_dir() else ():
            digest = kind_digest(path)
            if path.parent == ontology and path.name in shipped and digest is not None and read_ledger(layout).get(path.name) == digest:
                continue  # unedited: the shipped-kind step refreshes it whole
            doc = _load(path)
            if doc is not None and _retarget(doc):
                _dump(path, doc)
                tally.retargeted.add(f"{folder.name}/{path.name}")


def _installed(layout: VaultLayout) -> list[str]:
    doc = _load(layout.plugin_marker) if layout.plugin_marker.is_file() else None
    installed = doc.get("installed") if doc else None
    return [str(name) for name in cast("list[Any]", installed)] if isinstance(installed, list) else []


def _drop_ledger_keys(layout: VaultLayout) -> None:
    """Forget the old kind files in the shipped-kind ledger: nothing of that name is shipped or held any more."""
    path = layout.shipped_ledger
    if not path.is_file():
        return
    raw = _YAML.load(path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        return
    ledger = cast("dict[str, Any]", raw)
    stale = [f"{old}.yml" for old in KERNEL_KIND_RENAMES if f"{old}.yml" in ledger and not (layout.ontology_dir / f"{old}.yml").exists()]
    for name in stale:
        del ledger[name]
    if stale:
        _dump(path, ledger)


def _load(path: Path) -> dict[str, Any] | None:
    try:
        raw = _YAML.load(path.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001 — a file this cannot read is the loader's finding, not a reason to stop
        return None
    return cast("dict[str, Any]", raw) if isinstance(raw, dict) else None


def _dump(path: Path, doc: dict[str, Any]) -> None:
    buf = io.StringIO()
    _YAML.dump(doc, buf)
    atomic_write_text(path, buf.getvalue())


def _new_kind(match: re.Match[str]) -> str:
    return KERNEL_KIND_RENAMES[match.group(1)]


def _retarget(doc: dict[str, Any]) -> bool:
    """Point every mention of an old kind in one kind or aspect document at the new name; whether anything moved."""
    changed = False
    if doc.get("name") in KERNEL_KIND_RENAMES:
        doc["name"] = KERNEL_KIND_RENAMES[doc["name"]]
        changed = True
    for key in ("parents", "aspect_of"):
        values = cast("list[Any]", doc.get(key)) if isinstance(doc.get(key), list) else []
        for i, value in enumerate(values):
            if isinstance(value, str) and value in KERNEL_KIND_RENAMES:
                values[i] = KERNEL_KIND_RENAMES[value]
                changed = True
    for key in ("file_pattern", "root_pattern"):
        pattern = doc.get(key)
        if isinstance(pattern, str) and (moved := _new_pattern(pattern)) != pattern:
            doc[key] = moved
            changed = True
    return _retarget_fields(doc.get("fields")) or changed


def _new_pattern(pattern: str) -> str:
    parts = pattern.split("/")
    for i, part in enumerate(parts[:-1]):
        if i == 0 and part in ROOT_FOLDERS:
            parts[i] = ROOT_FOLDERS[part][1]
        elif i > 0 and part in NESTED_FOLDERS:
            parts[i] = NESTED_FOLDERS[part][1]
    return "/".join(parts)


def _retarget_fields(fields: object) -> bool:
    changed = False
    for spec in cast("list[Any]", fields) if isinstance(fields, list) else ():
        if not isinstance(spec, dict):
            continue
        entry = cast("dict[str, Any]", spec)
        for key in ("type", "kind"):
            written = entry.get(key)
            if isinstance(written, str) and (moved := _KIND_WORD.sub(_new_kind, written)) != written:
                entry[key] = moved
                changed = True
        changed = _retarget_fields(entry.get("fields")) or changed
    return changed


# --- the folders ---------------------------------------------------------------------------


def _move_folders(root: Path, tally: _Tally) -> None:
    """Move each folder an old pattern named to its new name, deepest first, so a nested move never loses its path."""
    found: list[tuple[Path, str, str]] = []
    for here, dirs, _files in os.walk(root):
        dirs[:] = [d for d in dirs if not d.startswith(".")]
        depth = len(Path(here).relative_to(root).parts)
        for name in dirs:
            rename = ROOT_FOLDERS.get(name) if depth == 0 else NESTED_FOLDERS.get(name)
            if rename is not None and _holds(Path(here) / name, rename[0]):
                found.append((Path(here) / name, name, rename[1]))
    for folder, _old, new in sorted(found, key=lambda f: -len(f[0].parts)):
        target = folder.with_name(new)
        files = sum(1 for p in folder.rglob("*") if p.is_file())
        if target.exists():
            if not _merge(folder, target):
                tally.notes.append(
                    f"left {folder.relative_to(root)}: {target.relative_to(root)} holds a file of the same name; merge them by hand"
                )
                continue
        else:
            folder.rename(target)
        tally.folders += 1
        tally.files_moved += files
        tally.moved[folder.relative_to(root).as_posix()] = target.relative_to(root).as_posix()


def _holds(folder: Path, kind: str) -> bool:
    """Whether ``folder`` holds a note of ``kind`` (by its old name or its new one)."""
    kinds = {kind, KERNEL_KIND_RENAMES[kind]}
    for path in folder.rglob("*.md"):
        match = _FRONT.match(_read(path) or "")
        held = _ANY_TYPE.search(match.group(2)) if match else None
        if held is not None and held.group("kind") in kinds:
            return True
    return False


def _merge(folder: Path, target: Path) -> bool:
    """Move ``folder``'s children into an existing ``target`` when no name collides; whether it did."""
    if any((target / child.name).exists() for child in folder.iterdir()):
        return False
    for child in folder.iterdir():
        shutil.move(str(child), str(target / child.name))
    folder.rmdir()
    return True


# --- the notes -----------------------------------------------------------------------------


def _notes(root: Path) -> list[Path]:
    return sorted(p for p in root.rglob("*.md") if not any(part.startswith(".") for part in p.relative_to(root).parts))


def _read(path: Path) -> str | None:
    try:
        return path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None


def _rewrite_note(path: Path, tally: _Tally) -> None:
    text = _read(path)
    if text is None or not _KIND_WORD.search(text):
        return
    match = _FRONT.match(text)
    front, rest = (match.group(2), text[match.end() :]) if match else ("", text)
    new_front = front
    if match is not None:
        new_front, retyped = _TYPE_LINE.subn(lambda m: m.group(1) + KERNEL_KIND_RENAMES[m.group(2)] + m.group(3), front, count=1)
        tally.retyped += retyped
        if (kind := _ANY_TYPE.search(new_front)) is not None and kind.group("kind") == "ask":
            new_front = _ASK_PAYLOAD_CLAIM.sub(r"\1assessment:", new_front)
    linked_front = _BARE_REF.sub(lambda m: f"{KERNEL_KIND_RENAMES[m.group(1)]}/", _ANCHOR.sub(_new_anchor, new_front))
    linked_rest = _ANCHOR.sub(_new_anchor, rest)
    if linked_front != new_front or linked_rest != rest:
        tally.relinked += 1
    if (linked_front, linked_rest) != (front, rest):
        atomic_write_text(path, f"{match.group(1)}{linked_front}{match.group(3)}{linked_rest}" if match else linked_rest)


def _new_anchor(match: re.Match[str]) -> str:
    return f"{match.group(1)}{KERNEL_KIND_RENAMES[match.group(2)]}/"


# --- the vault's own records ---------------------------------------------------------------


def _rewrite_records(layout: VaultLayout, tally: _Tally) -> None:
    _rewrite_retired(layout.vault_root / ".a2kay" / "retired-ids.json", tally)
    _rewrite_baseline(layout.validation_baseline, tally)
    config = config_path(layout.vault_root)
    text = _read(config) if config.is_file() else None
    if (
        text is not None
        and (moved := _BARE_REF.sub(lambda m: f"{KERNEL_KIND_RENAMES[m.group(1)]}/", _ANCHOR.sub(_new_anchor, text))) != text
    ):
        atomic_write_text(config, moved)
        tally.records.append(config.name)


def _rewrite_retired(path: Path, tally: _Tally) -> None:
    """Move the retired ids filed under an old kind to the new one, merging with ids the new name already holds."""
    text = _read(path) if path.is_file() else None
    if text is None:
        return
    retired = cast("dict[str, Any]", json.loads(text))
    if not any(old in retired for old in KERNEL_KIND_RENAMES):
        return
    for old, new in KERNEL_KIND_RENAMES.items():
        if old not in retired:
            continue
        was, held = retired.pop(old), retired.get(new)
        if isinstance(was, int) and isinstance(held, int):
            retired[new] = max(was, held)
        elif isinstance(was, list) and isinstance(held, list):
            retired[new] = sorted({*cast("list[str]", was), *cast("list[str]", held)})
        else:
            retired[new] = was if held is None else held
    atomic_write_text(path, json.dumps(dict(sorted(retired.items())), indent=2) + "\n")
    tally.records.append("the retired-ids ledger")


def _rewrite_baseline(path: Path, tally: _Tally) -> None:
    """Point the validation baseline's paths at the moved folders."""
    if not tally.moved or not path.is_file():
        return
    raw = _YAML.load(path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict) or not raw:
        return
    baseline = cast("dict[str, Any]", raw)
    renamed = {key: _moved_path(key, tally.moved) for key in list(baseline)}
    if all(key == new for key, new in renamed.items()):
        return
    for key, new in renamed.items():
        if key != new:
            baseline[new] = baseline.pop(key)
    _dump(path, baseline)
    tally.records.append("the validation baseline")


def _moved_path(rel: str, moved: dict[str, str]) -> str:
    for old, new in sorted(moved.items(), key=lambda m: -len(m[0])):
        if rel == old or rel.startswith(f"{old}/"):
            return _moved_path(new + rel[len(old) :], {o: n for o, n in moved.items() if o != old})
    return rel
