"""Rename kinds across a vault: the mechanism the kind-rename steps of ``a2kay migrate`` share.

A step names what moved in a :class:`KindRenames` (old kind -> new kind, the folders their patterns named, the fields
a renamed kind renamed with it) and :func:`rename_kinds` converts the vault in one idempotent pass, returning a
:class:`RenameTally` the step turns into its own sentences:

- **Kind files.** ``.a2kay/ontology/<old>.yml`` becomes ``<new>.yml``. A copy the vault never edited (the shipped-kind
  ledger says so) is replaced by the shipped file; an edited one is renamed and retargeted (its ``name``, its patterns'
  folders, ``parents``, ``aspect_of``, every ``link[...]`` and the renamed fields, with ``time`` and ``summary``), and
  the shipped-kind step after this one reports where it still differs. Every other kind file and aspect the vault
  edited has its mentions of the old kinds retargeted; an unedited one is refreshed by that later step.
- **Folders.** Each folder an old pattern named moves with everything in it (attachments included) to the new
  pattern's folder. Only a folder that holds an entity of the kind moves.
- **Entities.** Each note's ``type:``, every link anchor (``[[old/x|...]]`` -> ``[[new/x|...]]``,
  ``kay://entity/old/x``) in its frontmatter and body, a bare ``old/x`` ref that is a whole value in its frontmatter,
  and the renamed fields of a note of a renamed kind. Labels and aliases are left as written. Attachments are records
  as they were made and are not edited.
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
from typing import TYPE_CHECKING, cast

from any_frontmatter import round_trip_yaml
from atomic_io import atomic_write_text

from a2kay.bootstrap.install import kind_digest, read_ledger, shipped_ontology
from a2kay.core.vault.vault_config import config_path
from a2kay.core.vault.vault_paths import is_attachment

if TYPE_CHECKING:
    from a2kay.core.vault.layout import VaultLayout

_YAML = round_trip_yaml()
_FRONT = re.compile(r"\A(---[ \t]*\r?\n)(.*?)(\r?\n---)", re.DOTALL)
_ANY_TYPE = re.compile(r"^type:[ \t]*['\"]?(?P<kind>[\w.]+)['\"]?[ \t]*$", re.MULTILINE)


@dataclass(frozen=True)
class KindRenames:
    """What one rename step moves: kinds, the folders their patterns named, and fields a renamed kind renamed."""

    #: Old kind -> new kind.
    kinds: dict[str, str]
    #: A folder an old pattern named under a parent: the kind it held and its new name.
    nested_folders: dict[str, tuple[str, str]] = field(default_factory=dict)
    #: A folder an old pattern named at the vault's top: the kind it held and its new name.
    root_folders: dict[str, tuple[str, str]] = field(default_factory=dict)
    #: New kind -> {old field name: new field name}.
    fields: dict[str, dict[str, str]] = field(default_factory=dict)
    #: A key of an ``ask``'s payload named after an old kind -> its new name.
    ask_payload: dict[str, str] = field(default_factory=dict)

    def __post_init__(self) -> None:
        old = "|".join(self.kinds)
        object.__setattr__(self, "type_line", re.compile(rf"^(type:[ \t]*['\"]?)({old})(['\"]?[ \t]*)$", re.MULTILINE))
        object.__setattr__(self, "anchor", re.compile(rf"(\[\[|kay://entity/)({old})/"))
        # A ref that is a whole frontmatter value (``key: old/x``, ``- old/x``, ``[old/x, old/y]``), never a word in prose.
        object.__setattr__(self, "bare_ref", re.compile(rf"((?:^|[:,\[]|^[ \t]*-)[ \t]*['\"]?)({old})/(?=[\w-])", re.MULTILINE))
        object.__setattr__(self, "kind_word", re.compile(rf"\b({old})\b"))
        # Any ref inside a scalar that opens with one (``source_lost: old/x and old/y``, wrapped or not).
        object.__setattr__(self, "led_head", re.compile(rf"['\"\[]?(?:{old}|{'|'.join(self.kinds.values())})/[\w-]"))
        object.__setattr__(self, "led_ref", re.compile(rf"(?<=[\s'\"\[,(])({old})/(?=[\w-])"))

    type_line: re.Pattern[str] = field(init=False, repr=False, compare=False)
    anchor: re.Pattern[str] = field(init=False, repr=False, compare=False)
    bare_ref: re.Pattern[str] = field(init=False, repr=False, compare=False)
    kind_word: re.Pattern[str] = field(init=False, repr=False, compare=False)
    led_head: re.Pattern[str] = field(init=False, repr=False, compare=False)
    led_ref: re.Pattern[str] = field(init=False, repr=False, compare=False)

    def new(self, match: re.Match[str], group: int = 1) -> str:
        return self.kinds[match.group(group)]

    def relink(self, text: str, *, bare: bool) -> str:
        """``text`` with every anchor (and, in frontmatter, every bare ref) pointing at the new kinds."""
        linked = self.anchor.sub(lambda m: f"{m.group(1)}{self.kinds[m.group(2)]}/", text)
        if not bare:
            return linked
        linked = self.bare_ref.sub(lambda m: f"{m.group(1)}{self.kinds[m.group(2)]}/", linked)
        return self._relink_led_scalars(linked)

    def _relink_led_scalars(self, front: str) -> str:
        """Rewrite every ref in a frontmatter scalar whose own text opens with one, however it wraps over lines.

        ``bare_ref`` sees a ref only at the start of a value or of a line; a scalar naming two refs on one line, or
        wrapped so the second sits mid-line, kept it. A scalar that does not open with a ref is prose and is left.
        """
        lines = front.split("\n")
        key = re.compile(r"^([ \t]*)(?:-[ \t]+)?[^\s:#\-][^:]*:(?:[ \t]+(.*))?$")
        out: list[str] = []
        i = 0
        while i < len(lines):
            out.append(lines[i])
            m = key.match(lines[i])
            i += 1
            if m is None:
                continue
            indent = len(m.group(1))
            j = i
            while j < len(lines) and (not lines[j].strip() or len(lines[j]) - len(lines[j].lstrip()) > indent):
                j += 1
            head = (m.group(2) or "").strip()
            body = lines[i:j]
            if re.fullmatch(r"[>|][-+]?\d*", head):
                head = next((b.strip() for b in body if b.strip()), "")
            if not head or head.startswith("- ") or not self.led_head.match(head):
                continue
            out[-1] = self.led_ref.sub(lambda r: f"{self.kinds[r.group(1)]}/", lines[i - 1])
            out.extend(self.led_ref.sub(lambda r: f"{self.kinds[r.group(1)]}/", b) for b in body)
            i = j
        return "\n".join(out)


@dataclass
class RenameTally:
    """What one rename pass changed."""

    kind_files: list[str] = field(default_factory=list)
    retargeted: set[str] = field(default_factory=set)
    folders: int = 0
    files_moved: int = 0
    retyped: int = 0
    relinked: int = 0
    fields_renamed: dict[str, int] = field(default_factory=dict)
    records: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    moved: dict[str, str] = field(default_factory=dict)

    @property
    def changed(self) -> bool:
        return bool(self.kind_files or self.folders or self.retyped or self.relinked or self.fields_renamed)


def rename_kinds(layout: VaultLayout, renames: KindRenames) -> RenameTally:
    """Convert the vault at ``layout`` to ``renames``; a second run changes nothing."""
    tally = RenameTally()
    _rename_kind_files(layout, renames, tally)
    _move_folders(layout.vault_root, renames, tally)
    for path in notes(layout.vault_root):
        _rewrite_note(path, renames, tally)
    _rewrite_records(layout, renames, tally)
    return tally


# --- the kind files ------------------------------------------------------------------------


def _rename_kind_files(layout: VaultLayout, renames: KindRenames, tally: RenameTally) -> None:
    ontology = layout.ontology_dir
    if not ontology.is_dir():
        return
    shipped = shipped_ontology(installed(layout))
    ledger = read_ledger(layout)
    for old, new in renames.kinds.items():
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
            doc = load(target)
            if doc is not None and _retarget(doc, renames):
                dump(target, doc)
        tally.kind_files.append(f"{old} -> {new}")
    _drop_ledger_keys(layout, renames)
    ledger = read_ledger(layout)
    for folder in (ontology, layout.aspects_dir):
        for path in sorted(folder.glob("*.yml")) if folder.is_dir() else ():
            if (
                path.parent == ontology
                and path.name in shipped
                and (digest := kind_digest(path)) is not None
                and ledger.get(path.name) == digest
            ):
                continue  # unedited: the shipped-kind step refreshes it whole
            doc = load(path)
            if doc is not None and _retarget(doc, renames):
                dump(path, doc)
                tally.retargeted.add(f"{folder.name}/{path.name}")


def installed(layout: VaultLayout) -> list[str]:
    """The plugins the vault's marker says are installed."""
    doc = load(layout.plugin_marker) if layout.plugin_marker.is_file() else None
    held = doc.get("installed") if doc else None
    return [str(name) for name in cast("list[object]", held)] if isinstance(held, list) else []


def _drop_ledger_keys(layout: VaultLayout, renames: KindRenames) -> None:
    """Forget the old kind files in the shipped-kind ledger: nothing of that name is shipped or held any more."""
    path = layout.shipped_ledger
    if not path.is_file():
        return
    raw = _YAML.load(path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        return
    ledger = cast("dict[str, object]", raw)
    stale = [f"{old}.yml" for old in renames.kinds if f"{old}.yml" in ledger and not (layout.ontology_dir / f"{old}.yml").exists()]
    for name in stale:
        del ledger[name]
    if stale:
        dump(path, ledger)


def load(path: Path) -> dict[str, object] | None:
    """A YAML document as a round-trip map, or ``None`` when it cannot be read as one."""
    try:
        raw = _YAML.load(path.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001 — a file this cannot read is the loader's finding, not a reason to stop
        return None
    return cast("dict[str, object]", raw) if isinstance(raw, dict) else None


def dump(path: Path, doc: dict[str, object]) -> None:
    """Write a round-trip map back, comments and order kept."""
    buf = io.StringIO()
    _YAML.dump(doc, buf)
    atomic_write_text(path, buf.getvalue())


def _retarget(doc: dict[str, object], renames: KindRenames) -> bool:
    """Point every mention of an old kind in one kind or aspect document at the new name; whether anything moved."""
    changed = False
    if doc.get("name") in renames.kinds:
        doc["name"] = renames.kinds[doc["name"]]
        changed = True
    for key in ("parents", "aspect_of"):
        values = cast("list[object]", doc.get(key)) if isinstance(doc.get(key), list) else []
        for i, value in enumerate(values):
            if isinstance(value, str) and value in renames.kinds:
                values[i] = renames.kinds[value]
                changed = True
    for key in ("file_pattern", "root_pattern"):
        pattern = doc.get(key)
        if isinstance(pattern, str) and (moved := _new_pattern(pattern, renames)) != pattern:
            doc[key] = moved
            changed = True
    changed = _rename_declared_fields(doc, renames.fields.get(str(doc.get("name")), {})) or changed
    return _retarget_fields(doc.get("fields"), renames) or changed


def _new_pattern(pattern: str, renames: KindRenames) -> str:
    parts = pattern.split("/")
    for i, part in enumerate(parts[:-1]):
        if i == 0 and part in renames.root_folders:
            parts[i] = renames.root_folders[part][1]
        elif i > 0 and part in renames.nested_folders:
            parts[i] = renames.nested_folders[part][1]
    return "/".join(parts)


def _rename_declared_fields(doc: dict[str, object], renamed: dict[str, str]) -> bool:
    """Rename the fields a kind declares, and the ``time`` and ``summary`` entries that name them."""
    changed = False
    for spec in cast("list[object]", doc.get("fields")) if isinstance(doc.get("fields"), list) else ():
        if isinstance(spec, dict) and (name := cast("dict[str, object]", spec).get("name")) in renamed:
            spec["name"] = renamed[name]
            changed = True
    for key in ("time", "summary"):
        held = doc.get(key)
        if isinstance(held, str) and held in renamed:
            doc[key] = renamed[held]
            changed = True
        elif isinstance(held, list):
            for i, value in enumerate(cast("list[object]", held)):
                if isinstance(value, str) and value in renamed:
                    held[i] = renamed[value]
                    changed = True
    return changed


def _retarget_fields(fields: object, renames: KindRenames) -> bool:
    changed = False
    for spec in cast("list[object]", fields) if isinstance(fields, list) else ():
        if not isinstance(spec, dict):
            continue
        entry = cast("dict[str, object]", spec)
        for key in ("type", "kind"):
            written = entry.get(key)
            if isinstance(written, str) and (moved := renames.kind_word.sub(renames.new, written)) != written:
                entry[key] = moved
                changed = True
        changed = _retarget_fields(entry.get("fields"), renames) or changed
    return changed


# --- the folders ---------------------------------------------------------------------------


def _move_folders(root: Path, renames: KindRenames, tally: RenameTally) -> None:
    """Move each folder an old pattern named to its new name, deepest first, so a nested move never loses its path."""
    found: list[tuple[Path, str]] = []
    for here, dirs, _files in os.walk(root):
        dirs[:] = [d for d in dirs if not d.startswith(".")]
        depth = len(Path(here).relative_to(root).parts)
        for name in dirs:
            rename = renames.root_folders.get(name) if depth == 0 else renames.nested_folders.get(name)
            if rename is not None and _holds(Path(here) / name, {rename[0], renames.kinds[rename[0]]}):
                found.append((Path(here) / name, rename[1]))
    for folder, new in sorted(found, key=lambda f: -len(f[0].parts)):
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


def _holds(folder: Path, kinds: set[str]) -> bool:
    """Whether ``folder`` holds a note of one of ``kinds``."""
    for path in folder.rglob("*.md"):
        match = _FRONT.match(read(path) or "")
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


def notes(root: Path) -> list[Path]:
    """Every note of the vault: its Markdown files outside dot folders and attachments folders."""
    rels = {p: p.relative_to(root) for p in root.rglob("*.md")}
    return sorted(p for p, rel in rels.items() if not any(part.startswith(".") for part in rel.parts) and not is_attachment(rel))


def listed(root: Path, paths: list[Path]) -> str:
    """The vault-relative names of ``paths``, sorted and comma-joined: what a step's summary names, so a dry run and an apply agree."""
    return ", ".join(sorted(p.relative_to(root).as_posix() for p in paths))


def read(path: Path) -> str | None:
    """A file's text, or ``None`` when it cannot be read as UTF-8."""
    try:
        return path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None


def _rewrite_note(path: Path, renames: KindRenames, tally: RenameTally) -> None:
    text = read(path)
    if text is None or not renames.kind_word.search(text):
        return
    match = _FRONT.match(text)
    front, rest = (match.group(2), text[match.end() :]) if match else ("", text)
    new_front = front
    if match is not None:
        new_front, retyped = renames.type_line.subn(lambda m: m.group(1) + renames.kinds[m.group(2)] + m.group(3), front, count=1)
        tally.retyped += retyped
        kind = _ANY_TYPE.search(new_front)
        held = kind.group("kind") if kind else None
        if held == "ask":
            for old, new in renames.ask_payload.items():
                new_front = re.sub(rf"^([ \t]+){old}:", rf"\1{new}:", new_front, flags=re.MULTILINE)
        new_front = _rename_note_fields(path, new_front, renames.fields.get(held or "", {}), tally)
    linked_front = renames.relink(new_front, bare=True)
    linked_rest = renames.relink(rest, bare=False)
    if linked_front != new_front or linked_rest != rest:
        tally.relinked += 1
    if (linked_front, linked_rest) != (front, rest):
        atomic_write_text(path, f"{match.group(1)}{linked_front}{match.group(3)}{linked_rest}" if match else linked_rest)


def _rename_note_fields(path: Path, front: str, renamed: dict[str, str], tally: RenameTally) -> str:
    """Rename a note's top-level frontmatter keys; a key whose new name is already there is left, and named."""
    for old, new in renamed.items():
        line = re.compile(rf"^{re.escape(old)}(?=[ \t]*:)", re.MULTILINE)
        if not line.search(front):
            continue
        if re.search(rf"^{re.escape(new)}[ \t]*:", front, re.MULTILINE):
            tally.notes.append(f"left {old} in {path.name}: it holds {new} as well; keep one by hand")
            continue
        front = line.sub(new, front, count=1)
        tally.fields_renamed[old] = tally.fields_renamed.get(old, 0) + 1
    return front


# --- the vault's own records ---------------------------------------------------------------


def _rewrite_records(layout: VaultLayout, renames: KindRenames, tally: RenameTally) -> None:
    _rewrite_retired(layout.vault_root / ".a2kay" / "retired-ids.json", renames, tally)
    _rewrite_baseline(layout.validation_baseline, tally)
    config = config_path(layout.vault_root)
    text = read(config) if config.is_file() else None
    if text is not None and (moved := renames.relink(text, bare=True)) != text:
        atomic_write_text(config, moved)
        tally.records.append(config.name)


def _rewrite_retired(path: Path, renames: KindRenames, tally: RenameTally) -> None:
    """Move the retired ids filed under an old kind to the new one, merging with ids the new name already holds."""
    text = read(path) if path.is_file() else None
    if text is None:
        return
    retired = cast("dict[str, object]", json.loads(text))
    if not any(old in retired for old in renames.kinds):
        return
    for old, new in renames.kinds.items():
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


def _rewrite_baseline(path: Path, tally: RenameTally) -> None:
    """Point the validation baseline's paths at the moved folders."""
    if not tally.moved or not path.is_file():
        return
    raw = _YAML.load(path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict) or not raw:
        return
    baseline = cast("dict[str, object]", raw)
    renamed = {key: _moved_path(key, tally.moved) for key in list(baseline)}
    if all(key == new for key, new in renamed.items()):
        return
    for key, new in renamed.items():
        if key != new:
            baseline[new] = baseline.pop(key)
    dump(path, baseline)
    tally.records.append("the validation baseline")


def _moved_path(rel: str, moved: dict[str, str]) -> str:
    for old, new in sorted(moved.items(), key=lambda m: -len(m[0])):
        if rel == old or rel.startswith(f"{old}/"):
            return _moved_path(new + rel[len(old) :], {o: n for o, n in moved.items() if o != old})
    return rel


__all__ = ["KindRenames", "RenameTally", "dump", "installed", "load", "notes", "read", "rename_kinds"]
