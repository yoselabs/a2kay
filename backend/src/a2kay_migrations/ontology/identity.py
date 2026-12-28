from __future__ import annotations

import io
import re
from dataclasses import dataclass
from typing import TYPE_CHECKING

from any_frontmatter import round_trip_yaml
from atomic_io import atomic_write_text
from path_pattern import parse, placeholders, resolve, reverse_match
from ruamel.yaml.comments import CommentedMap

from a2kay.core.vault.attachments import attachments_dir
from a2kay.core.vault.vault_paths import is_attachment

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

    from a2kay.core.vault.layout import VaultLayout

_YAML = round_trip_yaml()

SHIPPED_POSITION_KINDS: dict[str, tuple[str, str]] = {
    "decision": ("{parent_path}/decisions/{n:04}-{slug}.md", "ADR {n:04}"),
    "list_item": ("{parent_path}/{n:04}-{slug}.md", "{n}"),
    "register_item": ("{parent_path}/{n:04}-{slug}.md", "{n}"),
}

_N_SLOT = re.compile(r"\{n(?::(\d+))?\}")
_ID_TYPE_BY_KIND = {"journal": "date", "conversation": "instant"}


@dataclass(frozen=True)
class _Position:
    """A kind that numbered its files by position: how it was placed, and the handle that keeps the number."""

    pattern: str
    handle_format: str


def migrate_kinds(layout: VaultLayout, say: Callable[[str], None]) -> dict[str, _Position]:
    positions: dict[str, _Position] = {name: _Position(*known) for name, known in SHIPPED_POSITION_KINDS.items()}
    declared: list[str] = []
    ontology = layout.ontology_dir
    for path in sorted(ontology.glob("*.yml")) if ontology.is_dir() else ():
        doc = _load(path, needs=_may_change_kind)
        if doc is None or "name" not in doc or doc.get("storage") == "inline" or "file_pattern" not in doc:
            continue
        name, pattern = str(doc["name"]), str(doc["file_pattern"])
        changed = False
        if _N_SLOT.search(pattern):
            handle = _handle_format(name, pattern)
            positions[name] = _Position(pattern, handle)
            pattern = _to_id_slots(pattern)
            doc["file_pattern"] = pattern
            if doc.get("parents") and "handle" not in doc:
                doc["handle"] = _flow({"format": handle, "scope": "parent"})
            changed = True
        if "id" not in doc:
            doc.insert(_after_name(doc), "id", _flow({"type": _id_type(name, pattern)}))
            changed = True
        if changed:
            buf = io.StringIO()
            _YAML.dump(doc, buf)
            atomic_write_text(path, buf.getvalue())
            declared.append(name)
    if declared:
        say(f"kinds declare their id now (and a handle where a number was a position under a parent): {', '.join(sorted(declared))}")
    return positions


def migrate_entities(layout: VaultLayout, positions: dict[str, _Position], say: Callable[[str], None]) -> None:
    root = layout.vault_root
    found = _unconverted(root, positions)
    converted = 0
    for kind, files in found.items():
        position = positions[kind]
        new_pattern = _to_id_slots(position.pattern)
        taken = _held_ids(root, kind, new_pattern)
        for path, captures, front in files:
            wanted = str(front.get("id", "")).strip()
            chosen = wanted if wanted.isdigit() and int(wanted) not in taken else str(max(taken, default=0) + 1)
            taken.add(int(chosen))
            _convert(root, path, captures, id_=chosen, new_pattern=new_pattern)
            converted += 1
    if converted:
        say(f"{converted} file(s) numbered by position now carry that number as their handle and their id in the file name")


def migrate_written_ids(layout: VaultLayout, say: Callable[[str], None]) -> None:
    root = layout.vault_root
    dropped = renamed = 0
    for by_id in _by_name_id(root, _id_patterns(layout)).values():
        taken = set(by_id)
        for id_, holders in by_id.items():
            holders.sort(key=lambda h: (not h.agreed, h.path))
            for index, held in enumerate(holders):
                target = held.path
                if index:
                    fresh = _next_number(taken) if _counts_ids(held.pattern) else _next_suffix(id_, taken)
                    target = root / resolve(held.pattern, {**held.captures, "id": fresh})
                    renamed += 1
                dropped += _rewrite(held.path, target)
    if dropped:
        say(f"{dropped} file(s) wrote their id in the name and in the frontmatter; the frontmatter copy is gone")
    if renamed:
        say(f"{renamed} file(s) shared an id with another file of their kind; each took the next free suffix (or number)")


@dataclass(frozen=True)
class _Holder:
    """A file that holds a name id: where, by which pattern, what the path filled, and whether its frontmatter id agreed."""

    path: Path
    pattern: str
    captures: dict[str, str]
    agreed: bool


def _by_name_id(root: Path, patterns: dict[str, list[str]]) -> dict[str, dict[str, list[_Holder]]]:
    seen: dict[str, dict[str, list[_Holder]]] = {}
    for path in _notes(root):
        split = _read(path)
        kind = None if split is None else str(split[0].get("type"))
        if split is None or kind not in patterns:
            continue
        rel = path.relative_to(root).as_posix()
        for pattern in patterns[kind]:
            captures = reverse_match(pattern, rel)
            if captures is not None and "id" in captures:
                agreed = str(split[0].get("id", "")).strip() == captures["id"]
                seen.setdefault(kind, {}).setdefault(captures["id"], []).append(_Holder(path, pattern, captures, agreed))
                break
    return seen


def _counts_ids(pattern: str) -> bool:
    return any(p.name == "id" and p.width is not None for p in parse(pattern))


def _next_number(taken: set[str]) -> str:
    fresh = str(max((int(t) for t in taken if t.isdigit()), default=0) + 1)
    taken.add(fresh)
    return fresh


def _next_suffix(id_: str, taken: set[str]) -> str:
    n = 2
    while f"{id_}-{n}" in taken:
        n += 1
    taken.add(f"{id_}-{n}")
    return f"{id_}-{n}"


def _rewrite(path: Path, target: Path) -> int:
    split = _read(path)
    assert split is not None  # noqa: S101
    front, rest = split
    had_id = front.pop("id", None) is not None
    if had_id or target != path:
        atomic_write_text(path, _join(front, rest))
    if target != path:
        _move(path, target)
    return int(had_id)


def _id_patterns(layout: VaultLayout) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    ontology = layout.ontology_dir
    for path in sorted(ontology.glob("*.yml")) if ontology.is_dir() else ():
        doc = _load(path, needs=_may_spell_id)
        if doc is None or "name" not in doc or doc.get("storage") == "inline":
            continue
        found = [str(doc[k]) for k in ("file_pattern", "root_pattern") if k in doc and "id" in placeholders(str(doc[k]))]
        if found:
            out[str(doc["name"])] = found
    return out


_FRONT = re.compile(r"\A---[ \t]*\r?\n(?P<front>.*?)\r?\n---[ \t]*(?:\r?\n|\Z)", re.DOTALL)


def _split(text: str) -> tuple[CommentedMap, str] | None:
    match = _FRONT.match(text)
    if match is None:
        return None
    try:
        front = _YAML.load(match["front"])
    except Exception:  # noqa: BLE001
        return None
    return (front, text[match.end() :]) if isinstance(front, CommentedMap) else None


def _join(front: CommentedMap, rest: str) -> str:
    buf = io.StringIO()
    _YAML.dump(front, buf)
    return f"---\n{buf.getvalue()}---\n{rest}"


def _notes(root: Path) -> list[Path]:
    rels = {p: p.relative_to(root) for p in root.rglob("*.md")}
    return sorted(p for p, rel in rels.items() if not any(part.startswith(".") for part in rel.parts) and not is_attachment(rel))


def _unconverted(root: Path, positions: dict[str, _Position]) -> dict[str, list[tuple[Path, dict[str, str], dict[str, object]]]]:
    out: dict[str, list[tuple[Path, dict[str, str], dict[str, object]]]] = {}
    for path in _notes(root):
        split = _read(path)
        if split is None:
            continue
        kind = split[0].get("type")
        position = positions.get(str(kind)) if kind is not None else None
        if position is None or "handle" in split[0]:
            continue
        captures = reverse_match(position.pattern, path.relative_to(root).as_posix())
        if captures is not None and "n" in captures:
            out.setdefault(str(kind), []).append((path, captures, dict(split[0])))
    return out


def _held_ids(root: Path, kind: str, new_pattern: str) -> set[int]:
    held: set[int] = set()
    for path in _notes(root):
        captures = reverse_match(new_pattern, path.relative_to(root).as_posix())
        if captures is None or not captures.get("id", "").isdigit():
            continue
        split = _read(path)
        if split is not None and split[0].get("type") == kind and "handle" in split[0]:
            held.add(int(captures["id"]))
    return held


def _convert(root: Path, path: Path, captures: dict[str, str], *, id_: str, new_pattern: str) -> None:
    split = _read(path)
    assert split is not None  # noqa: S101
    front, rest = split
    front.pop("id", None)
    front["handle"] = int(captures["n"])
    args = {k: v for k, v in captures.items() if k != "n"}
    target = root / resolve(new_pattern, {**args, "id": id_})
    atomic_write_text(path, _join(front, rest))
    if target == path:
        return
    _move(path, target)


def _move(path: Path, target: Path) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    old_attachments = attachments_dir(path)
    path.rename(target)
    if old_attachments.is_dir():
        old_attachments.rename(attachments_dir(target))


def _read(path: Path) -> tuple[CommentedMap, str] | None:
    try:
        return _split(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError):
        return None


def _to_id_slots(pattern: str) -> str:
    return _N_SLOT.sub(lambda m: "{id" + (f":{m[1]}" if m[1] else "") + "}", pattern)


def _handle_format(name: str, pattern: str) -> str:
    if name in SHIPPED_POSITION_KINDS:
        return SHIPPED_POSITION_KINDS[name][1]
    match = _N_SLOT.search(pattern)
    return "{n:" + match[1] + "}" if match and match[1] else "{n}"


def _id_type(name: str, pattern: str) -> str:
    slots = set(placeholders(pattern))
    if "id" in slots:
        return _ID_TYPE_BY_KIND.get(name, "number")
    return "slug" if "slug" in slots else "given"


def _load(path: Path, *, needs: Callable[[str], bool] | None = None) -> CommentedMap | None:
    try:
        text = path.read_text(encoding="utf-8")
        if needs is not None and not needs(text):
            return None
        raw = _YAML.load(text)
    except Exception:  # noqa: BLE001
        return None
    return raw if isinstance(raw, CommentedMap) else None


_DECLARES_ID = re.compile(r"^id\s*:", re.MULTILINE)


def _may_change_kind(text: str) -> bool:
    return "{n" in text or not _DECLARES_ID.search(text)


def _may_spell_id(text: str) -> bool:
    return "{id" in text


def _after_name(doc: CommentedMap) -> int:
    return list(doc).index("name") + 1 if "name" in doc else 0


def _flow(values: dict[str, str]) -> CommentedMap:
    mapping = CommentedMap(values)
    mapping.fa.set_flow_style()
    return mapping


__all__ = ["SHIPPED_POSITION_KINDS", "migrate_entities", "migrate_kinds", "migrate_written_ids"]
