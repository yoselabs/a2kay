"""Observations by month, by method, naming their source (ADR 0055, vault format 4): a step of ``a2kay migrate``.

The step converts a vault in one idempotent pass and says in a sentence what it changed:

- **The kind file.** A copy of ``observation.yml`` the vault never edited was already replaced by the shipped one
  (the shipped-kind step); an edited one is retargeted: its patterns gain the month folders
  (``{parent_path}/observations/{yyyy}/{mm}/{slug}.md``, and the root pattern ``Observations/{yyyy}/{mm}/{slug}.md``),
  ``nature`` takes the five methods, ``attributed_to`` becomes a set, and the fields it lacks (``last_seen``,
  ``about_time``, ``restates``, ``derived_from`` and ``source_lost``), ``exactly_one`` (one of the two, ADR 0062)
  and ``novelty`` are added from the shipped kind.
  The pattern change and the moves land in one step: a file in a month folder under the old pattern would be unplaced.
- **The files.** Each observation outside a month folder moves into ``observations/{yyyy}/{mm}/`` beside it, the
  month read from ``date`` (else ``created``), its attachments folder with it. Links are ``type/id``, so no link
  changes. One with no date to read is left and named.
- **The fields.** ``nature`` is rewritten from its old force to the method (``experience`` -> ``observed``;
  ``assertion``, ``ask``, ``announcement`` -> ``said``; ``measurement`` -> ``measured``), the old word kept in
  ``extra.nature_was``. A single ``attributed_to`` becomes a one-element list.
- **Links that are no source.** A ``derived_from`` link to a kind that holds no record of the act (the research
  it sits in, an option, another observation) moves to ``related``: the link is kept, and ``derived_from`` takes
  only the records it now accepts, so no link is left unbound.
- **No source.** An observation with no ``derived_from`` is not refused here: the step names each one it touched,
  the doctor counts them (``missing``), and the next write to one asks for its source.
"""

from __future__ import annotations

import io
import re
import shutil
from dataclasses import dataclass, field
from importlib.resources import files
from pathlib import Path
from typing import TYPE_CHECKING, cast

from any_frontmatter import round_trip_yaml
from atomic_io import atomic_write_text
from ruamel.yaml.comments import CommentedMap, CommentedSeq

from a2kay.core.vault.vault_paths import is_attachment

if TYPE_CHECKING:
    from collections.abc import Callable

    from a2kay.core.vault.layout import VaultLayout

KIND = "observation"
#: The old ``nature`` values (a force) and the method each one was got by.
NATURE_REWRITES: dict[str, str] = {
    "experience": "observed",
    "assertion": "said",
    "ask": "said",
    "announcement": "said",
    "measurement": "measured",
}
#: The kinds a record of an act lives in: what an observation's ``derived_from`` takes (ADR 0055).
RECORD_KINDS = frozenset({"conversation", "source", "doc", "inbox", "journal", "experiment"})
_LINK_KIND = re.compile(r"^(?:\[\[)?(?P<kind>[a-z_]+)/[^\s|\]]+")
_LINK_TYPE = re.compile(r"link\[(?P<kinds>[a-z_|]+)\]")
_OLD_PATTERN = "{parent_path}/observations/{slug}.md"
_NEW_PATTERN = "{parent_path}/observations/{yyyy}/{mm}/{slug}.md"
_ROOT_PATTERN = "Observations/{yyyy}/{mm}/{slug}.md"
_ADDED_FIELDS = ("last_seen", "about_time", "derived_from", "source_lost", "restates")

_YAML = round_trip_yaml()
_FRONT = re.compile(r"\A---[ \t]*\r?\n(?P<front>.*?)\r?\n---[ \t]*(?:\r?\n|\Z)", re.DOTALL)
_MONTH = re.compile(r"^(?P<yyyy>\d{4})-(?P<mm>\d{2})")
_TYPE_LINE = re.compile(r"^type:[ \t]*['\"]?observation['\"]?[ \t]*$", re.MULTILINE)


@dataclass
class _Tally:
    kind_file: list[str] = field(default_factory=list)
    moved: dict[str, str] = field(default_factory=dict)
    natures: int = 0
    records: frozenset[str] = frozenset()
    relinked: int = 0
    wrapped: int = 0
    undated: list[str] = field(default_factory=list)
    blocked: list[str] = field(default_factory=list)
    sourceless: list[str] = field(default_factory=list)


def migrate_observations(layout: VaultLayout, say: Callable[[str], None]) -> None:
    """Convert the observations of the vault at ``layout`` to month folders, methods and lists of speakers."""
    tally = _Tally()
    _kind_file(layout, tally)
    tally.records = _record_kinds(layout)
    root = layout.vault_root
    for path in _notes(root):
        _note(root, path, tally)
    _rewrite_baseline(layout.validation_baseline, tally)
    if tally.kind_file:
        say(f"ontology/observation.yml (edited by you) is filed by month and names its source now: {', '.join(tally.kind_file)}")
    if tally.moved or tally.natures or tally.wrapped:
        say(
            f"observations are filed by the month they happened (ADR 0055): {len(tally.moved)} moved into month folders, "
            f"{tally.natures} nature(s) rewritten to the method (the old word kept in extra.nature_was), "
            f"{tally.wrapped} attributed_to wrapped in a list"
        )
    if tally.relinked:
        say(
            f"{tally.relinked} derived_from link(s) named no record (a research, an option, another observation): "
            "moved to related, where the link is kept; derived_from takes the record an observation came from"
        )
    if tally.undated:
        say(f"left {len(tally.undated)} observation(s) with no date to file them by; give each a date: {', '.join(tally.undated)}")
    if tally.blocked:
        say(f"left {len(tally.blocked)} observation(s) whose month folder already holds a file of that name: {', '.join(tally.blocked)}")
    if tally.sourceless:
        say(
            f"{len(tally.sourceless)} observation(s) name no source (derived_from): left as they are; the doctor counts them "
            "and the next write to one asks for the record it came from"
        )
        for rel in tally.sourceless:
            say(f"  no source: {rel}")


# --- the kind file -------------------------------------------------------------------------


_EXACTLY_ONE_SOURCE = [
    {
        "fields": ["derived_from", "source_lost"],
        "hint": "cite the record it came from (for a dictation, file the dictation as an inbox item or doc first and cite it); "
        "if no record exists any more, say so in source_lost, a short plain-text reason",
    }
]


def _kind_file(layout: VaultLayout, tally: _Tally) -> None:
    path = layout.ontology_dir / f"{KIND}.yml"
    doc = _load(path) if path.is_file() else None
    if doc is None:
        return
    shipped = _load(Path(str(files("a2kay.bootstrap"))) / "plugins" / "kernel" / "ontology" / f"{KIND}.yml")
    assert shipped is not None  # noqa: S101 — the package ships it
    if doc.get("file_pattern") == _OLD_PATTERN:
        doc["file_pattern"] = _NEW_PATTERN
        tally.kind_file.append("month folders")
    if "root_pattern" not in doc and doc.get("file_pattern") == _NEW_PATTERN:
        doc.insert(list(doc).index("file_pattern") + 1, "root_pattern", _ROOT_PATTERN)
        tally.kind_file.append("a root pattern")
    fields = doc.get("fields")
    specs: dict[str, CommentedMap] = (
        {str(f.get("name")): f for f in cast("list[object]", fields) if isinstance(f, CommentedMap)} if isinstance(fields, list) else {}
    )
    nature = specs.get("nature")
    enum = nature.get("enum") if nature is not None else None
    if nature is not None and isinstance(enum, list) and any(str(v) in NATURE_REWRITES for v in cast("list[object]", enum)):
        nature["enum"] = _flow_seq(["said", "observed", "measured", "estimated", "simulated"])
        tally.kind_file.append("nature by method")
    speaker = specs.get("attributed_to")
    if speaker is not None and str(speaker.get("type", "")).startswith("link["):
        speaker["type"] = f"set[{speaker['type']}]"
        tally.kind_file.append("attributed_to a set")
    shipped_fields: dict[str, object] = {str(cast("CommentedMap", f)["name"]): f for f in cast("list[object]", shipped["fields"])}
    added = [name for name in _ADDED_FIELDS if name not in specs]
    if added and isinstance(fields, list):
        for name in added:
            cast("CommentedSeq", fields).append(shipped_fields[name])
        tally.kind_file.append(f"fields {', '.join(added)}")
    if "novelty" not in doc and "novelty" in shipped:
        doc.insert(list(doc).index("fields"), "novelty", shipped["novelty"])
        tally.kind_file.append("novelty")
    if "exactly_one" not in doc and "anchors" not in doc:
        # Frozen at this format: the shipped kind now says the same as `anchors`, but this step must not move with it.
        doc.insert(list(doc).index("fields"), "exactly_one", _EXACTLY_ONE_SOURCE)
        tally.kind_file.append("exactly_one source")
    if tally.kind_file:
        _dump(path, doc)


# --- the notes -----------------------------------------------------------------------------


def _note(root: Path, path: Path, tally: _Tally) -> None:
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return
    match = _FRONT.match(text)
    if match is None or not _TYPE_LINE.search(match["front"]):
        return
    try:
        front = _YAML.load(match["front"])
    except Exception:  # noqa: BLE001 — a note this cannot read is the doctor's finding, not this step's
        return
    if not isinstance(front, CommentedMap) or front.get("type") != KIND:
        return
    rel = path.relative_to(root).as_posix()
    touched = _fields(front, tally)
    if touched:
        buf = io.StringIO()
        _YAML.dump(front, buf)
        atomic_write_text(path, f"---\n{buf.getvalue()}---\n{text[match.end() :]}")
    moved = _move(root, path, front, tally)
    if (touched or moved) and _empty(front.get("derived_from")):
        tally.sourceless.append(moved or rel)


def _fields(front: CommentedMap, tally: _Tally) -> bool:
    changed = False
    old = front.get("nature")
    if isinstance(old, str) and old in NATURE_REWRITES:
        front["nature"] = NATURE_REWRITES[old]
        extra = front.get("extra")
        if not isinstance(extra, dict):
            extra = CommentedMap()
            front["extra"] = extra
        cast("CommentedMap", extra)["nature_was"] = old
        tally.natures += 1
        changed = True
    if _relink(front, tally.records):
        tally.relinked += 1
        changed = True
    speaker = front.get("attributed_to")
    if isinstance(speaker, str) and speaker.strip():
        front["attributed_to"] = CommentedSeq([speaker])
        tally.wrapped += 1
        changed = True
    return changed


def _relink(front: CommentedMap, records: frozenset[str]) -> bool:
    """Move each ``derived_from`` link to a kind that is no record into ``related``; whether any moved."""
    values = _values(front.get("derived_from"))
    strays = [v for v in values if (kind := _kind_of(v)) is not None and kind not in records]
    if not strays:
        return False
    kept = [v for v in values if v not in strays]
    others = _values(front.get("related"))
    joined = CommentedSeq([*others, *(v for v in strays if v not in others)])
    if kept:
        front["derived_from"] = CommentedSeq(kept)
    else:
        del front["derived_from"]
    front["related"] = joined
    return True


def _values(held: object) -> list[object]:
    """A stored set's members, a single value as one."""
    if isinstance(held, list):
        return list(cast("list[object]", held))
    return [held] if isinstance(held, str) and held.strip() else []


def _kind_of(value: object) -> str | None:
    """The kind a stored link names (``[[research/x|...]]``, ``research/x``); ``None`` for a bare name."""
    found = _LINK_KIND.match(value.strip()) if isinstance(value, str) else None
    return found["kind"] if found else None


def _record_kinds(layout: VaultLayout) -> frozenset[str]:
    """The kinds the vault's ``derived_from`` on observation takes: the records an act lives in."""
    doc = _load(layout.ontology_dir / f"{KIND}.yml") if (layout.ontology_dir / f"{KIND}.yml").is_file() else None
    fields = doc.get("fields") if doc is not None else None
    for spec in cast("list[object]", fields) if isinstance(fields, list) else []:
        if isinstance(spec, CommentedMap) and spec.get("name") == "derived_from":
            found = _LINK_TYPE.search(str(spec.get("type", "")))
            if found and found["kinds"] != "any":
                return frozenset(found["kinds"].split("|"))
    return RECORD_KINDS


def _move(root: Path, path: Path, front: CommentedMap, tally: _Tally) -> str | None:
    """Move a note filed directly in an ``observations`` folder into its month folder; the new path, or ``None``."""
    if path.parent.name.casefold() != "observations":
        return None
    rel = path.relative_to(root).as_posix()
    month = _month(front.get("date")) or _month(front.get("created"))
    if month is None:
        tally.undated.append(rel)
        return None
    folder = path.parent / month[0] / month[1]
    target = folder / path.name
    attachments = path.with_name(f"{path.stem}.attachments")
    if target.exists() or (attachments.exists() and (folder / attachments.name).exists()):
        tally.blocked.append(rel)
        return None
    folder.mkdir(parents=True, exist_ok=True)
    path.replace(target)
    if attachments.is_dir():
        shutil.move(attachments, folder / attachments.name)
    new = target.relative_to(root).as_posix()
    tally.moved[rel] = new
    return new


def _month(value: object) -> tuple[str, str] | None:
    """``(yyyy, mm)`` of a stored date or timestamp, as written (no timezone shift)."""
    if value is None:
        return None
    text = value.isoformat() if hasattr(value, "isoformat") else str(value)
    found = _MONTH.match(text.strip())
    return (found["yyyy"], found["mm"]) if found else None


def _empty(value: object) -> bool:
    if value is None:
        return True
    if isinstance(value, (list, dict, str)):
        return not value
    return False


def _rewrite_baseline(path: Path, tally: _Tally) -> None:
    """Point the validation baseline's paths at the moved files."""
    if not tally.moved or not path.is_file():
        return
    baseline = _load(path)
    if baseline is None or not any(str(key) in tally.moved for key in cast("list[object]", list(baseline))):
        return
    for old, new in tally.moved.items():
        if old in baseline:
            baseline[new] = baseline.pop(old)
    _dump(path, baseline)


# --- the files -----------------------------------------------------------------------------


def _notes(root: Path) -> list[Path]:
    rels = {p: p.relative_to(root) for p in root.rglob("*.md")}
    return sorted(p for p, rel in rels.items() if not any(part.startswith(".") for part in rel.parts) and not is_attachment(rel))


def _load(path: Path) -> CommentedMap | None:
    try:
        raw = _YAML.load(path.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001 — a file this cannot read is the loader's finding, not a reason to stop
        return None
    return raw if isinstance(raw, CommentedMap) else None


def _dump(path: Path, doc: CommentedMap) -> None:
    buf = io.StringIO()
    _YAML.dump(doc, buf)
    atomic_write_text(path, buf.getvalue())


def _flow_seq(values: list[str]) -> CommentedSeq:
    seq = CommentedSeq(values)
    seq.fa.set_flow_style()
    return seq


__all__ = ["NATURE_REWRITES", "RECORD_KINDS", "migrate_observations"]
