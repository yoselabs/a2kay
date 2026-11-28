"""Identity migration: a kind declares its id, and a position under a parent becomes a handle (ADR 0050).

Two steps of ``a2kay migrate``, both idempotent, both reporting in a sentence what they changed:

1. **Kinds declare their id.** A kind file in ``.a2kay/ontology/`` with no ``id:`` gets one, read off its
   pattern (``{id}`` is a number, a bare ``{slug}`` a slug). A file pattern that still spells ``{n}``, the
   position among a parent's files that ADR 0036 had, becomes ``{id}``, and a kind with parents gets the
   ``handle`` that carries the old number (``ADR {n:04}`` for a decision, the bare number otherwise).
2. **Entities follow.** A decision (or any kind whose pattern had ``{n}``) that has no ``handle`` yet gets its
   per-folder number as ``handle``, its global ``id`` out of the frontmatter and into its file name, and its file
   (and attachments folder) renamed. An id that is missing, or that another file of the kind already holds
   (fourteen projects each numbering their decisions ``0001``), is replaced by the next free one. Links are
   untouched: they already name ``type/id``.
3. **An id is written once.** A file of a kind whose pattern carries ``{id}`` has it in its name, so a frontmatter ``id``
   goes (ADR 0036). Where two files of a kind then hold one name id (a journal per project on the same day), the file
   whose frontmatter agreed keeps it and the others take ``-2``, ``-3``: the ids of one kind are one set.
"""

from __future__ import annotations

import io
import re
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, cast

from any_frontmatter import round_trip_yaml
from atomic_io import atomic_write_text
from path_pattern import parse, placeholders, resolve, reverse_match
from ruamel.yaml.comments import CommentedMap

from a2kay.core.attachments import attachments_dir
from a2kay.core.vault_paths import is_attachment

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

    from a2kay.core.layout import VaultLayout

_YAML = round_trip_yaml()

#: What the kinds that numbered their files with ``{n}`` looked like, for a vault whose copy was already replaced
#: by the shipped one: ``(file pattern, handle format)``. A custom kind with ``{n}`` is read off its own file.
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
    """Declare ``id`` (and ``handle``) in the vault's kind files; the position kinds, by name, for :func:`migrate_entities`."""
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
    """Turn each position-numbered file's folder number into a ``handle`` and its global id into its file name."""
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
    """Drop the frontmatter ``id`` of every file whose kind names it in the file name; give a repeated name id a suffix."""
    root = layout.vault_root
    dropped = renamed = 0
    for by_id in _by_name_id(root, _id_patterns(layout)).values():
        taken = set(by_id)
        for id_, holders in by_id.items():
            holders.sort(key=lambda h: (not h.agreed, h.path))  # the file that wrote the same id keeps it, else the first by path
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
    """``kind -> name id -> the files holding it``, over the notes of the kinds that spell ``{id}`` in their names."""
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
    """Whether ``pattern`` spells its id as a number (``{id:04}``): such a slot takes digits only, so no ``-2`` suffix fits."""
    return any(p.name == "id" and p.width is not None for p in parse(pattern))


def _next_number(taken: set[str]) -> str:
    """The id after the highest number ``taken`` holds (``taken`` gains it); a suffixed or non-number id is not counted."""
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
    """Write ``path`` without its frontmatter ``id`` and move it to ``target``; 1 when an id was dropped, else 0."""
    split = _read(path)
    assert split is not None  # noqa: S101 — it was read as an entity a moment ago
    front, rest = split
    had_id = front.pop("id", None) is not None
    if had_id or target != path:
        atomic_write_text(path, _join(front, rest))
    if target != path:
        _move(path, target)
    return int(had_id)


def _id_patterns(layout: VaultLayout) -> dict[str, list[str]]:
    """Per kind, the file patterns (nested first, then root) of the vault's kind files that spell an ``{id}`` slot."""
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
    """A note's frontmatter as a round-trip mapping, and the text after it; ``None`` when it has none."""
    match = _FRONT.match(text)
    if match is None:
        return None
    try:
        front = _YAML.load(match["front"])
    except Exception:  # noqa: BLE001 — a note this cannot read is not one of the entities it migrates
        return None
    return (front, text[match.end() :]) if isinstance(front, CommentedMap) else None


def _join(front: CommentedMap, rest: str) -> str:
    buf = io.StringIO()
    _YAML.dump(front, buf)
    return f"---\n{buf.getvalue()}---\n{rest}"


def _notes(root: Path) -> list[Path]:
    """The vault's markdown notes: not a dot-folder's, not an attachment's."""
    rels = {p: p.relative_to(root) for p in root.rglob("*.md")}
    return sorted(p for p, rel in rels.items() if not any(part.startswith(".") for part in rel.parts) and not is_attachment(rel))


def _unconverted(root: Path, positions: dict[str, _Position]) -> dict[str, list[tuple[Path, dict[str, str], dict[str, Any]]]]:
    out: dict[str, list[tuple[Path, dict[str, str], dict[str, Any]]]] = {}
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
    """The numeric ids the kind's already-converted files hold in their names."""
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
    assert split is not None  # noqa: S101 — it was read as an entity a moment ago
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
    """Rename a note and its attachments folder."""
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
    """``pattern`` with each ``{n}`` slot spelled ``{id}``, its width kept."""
    return _N_SLOT.sub(lambda m: "{id" + (f":{m[1]}" if m[1] else "") + "}", pattern)


def _handle_format(name: str, pattern: str) -> str:
    """The handle format that shows a position as people wrote it: ``ADR 0007`` for a decision, else the number."""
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
    """``path`` as a round-trip map, or ``None``: unreadable, not a map, or its text fails ``needs``.

    ``needs`` passes over a file a step can tell from its text alone that it leaves as it is: a
    migration runs every step over every kind file, and the parse is nearly all of its time."""
    try:
        text = path.read_text(encoding="utf-8")
        if needs is not None and not needs(text):
            return None
        raw = _YAML.load(text)
    except Exception:  # noqa: BLE001 — a file this cannot read is the loader's finding, not a reason to stop
        return None
    return cast("CommentedMap", raw) if isinstance(raw, CommentedMap) else None


#: A top-level ``id`` key written in block style, the way every kind file is.
_DECLARES_ID = re.compile(r"^id\s*:", re.MULTILINE)


def _may_change_kind(text: str) -> bool:
    """False only for a kind file :func:`migrate_kinds` certainly leaves: it declares ``id`` and numbers nothing by position."""
    return "{n" in text or not _DECLARES_ID.search(text)


def _may_spell_id(text: str) -> bool:
    """False only for a kind file none of whose patterns can have an ``{id}`` slot."""
    return "{id" in text


def _after_name(doc: CommentedMap) -> int:
    return list(doc).index("name") + 1 if "name" in doc else 0


def _flow(values: dict[str, str]) -> CommentedMap:
    mapping = CommentedMap(values)
    mapping.fa.set_flow_style()
    return mapping


__all__ = ["SHIPPED_POSITION_KINDS", "migrate_entities", "migrate_kinds", "migrate_written_ids"]
