from __future__ import annotations

import re
from typing import TYPE_CHECKING, cast

from any_frontmatter import round_trip_yaml
from atomic_io import atomic_write_text
from lean_wire import is_empty

from a2kay.core.vault.vault_format import PREDATES_PROVENANCE
from a2kay.core.vault.vault_paths import is_attachment
from a2kay_migrations.knowledge.observations import RECORD_KINDS

if TYPE_CHECKING:
    from collections.abc import Callable, Collection
    from pathlib import Path

    from a2kay.core.vault.layout import VaultLayout

REQUIRES: dict[str, tuple[str, ...]] = {
    "decision": ("derived_from", "source_lost"),
    "question": ("derived_from", "source_lost"),
    "assessment": ("evidence", "derived_from", "source_lost"),
    "option": ("evidence", "derived_from", "source_lost"),
}
_YAML = round_trip_yaml()
_FRONT = re.compile(r"\A---[ \t]*\r?\n(?P<front>.*?)\r?\n---[ \t]*(?:\r?\n|\Z)", re.DOTALL)
_TYPE = re.compile(r"^type:[ \t]*['\"]?(?P<kind>[a-z_]+)['\"]?[ \t]*$", re.MULTILINE)
_LINK = re.compile(r"^(?:\[\[)?(?P<kind>[a-z_]+)/(?P<id>[^\s|\]]+)")


def migrate_provenance(layout: VaultLayout, say: Callable[[str], None]) -> None:
    root = layout.vault_root
    _relink_all(root, say)
    stamped: dict[str, int] = {}
    skipped: list[str] = []
    for path in _notes(root):
        kind = _stamp(path, skipped_into=skipped, rel=path.relative_to(root).as_posix())
        if kind is not None:
            stamped[kind] = stamped.get(kind, 0) + 1
    if stamped:
        parts = ", ".join(f"{n} {kind}(s)" for kind, n in sorted(stamped.items()))
        say(
            f"stamped source_lost on {sum(stamped.values())} judgement(s): {parts}; each says it predates provenance "
            "fields, and the doctor counts them as provenance_predates"
        )
    if skipped:
        say(f"skipped {len(skipped)} judgement(s) holding an empty source_lost; give each a reason or a record: {', '.join(skipped)}")


def _stamp(path: Path, *, skipped_into: list[str], rel: str) -> str | None:
    try:
        text = path.read_bytes().decode("utf-8")
    except (OSError, UnicodeDecodeError):
        return None
    read = _judgement(text)
    if read is None:
        return None
    match, kind, held = read
    if any(not is_empty(held.get(name)) for name in REQUIRES[kind]):
        return None
    if "source_lost" in held:
        skipped_into.append(rel)
        return None
    newline = "\r\n" if "\r\n" in match["front"] or text.startswith("---\r\n") else "\n"
    end = match.end("front")
    atomic_write_text(path, f'{text[:end]}{newline}source_lost: "{PREDATES_PROVENANCE}"{text[end:]}')
    return kind


def _judgement(text: str, kinds: Collection[str] = tuple(REQUIRES)) -> tuple[re.Match[str], str, dict[str, object]] | None:
    match = _FRONT.match(text)
    found = _TYPE.search(match["front"]) if match is not None else None
    if match is None or found is None or found["kind"] not in kinds:
        return None
    try:
        front = _YAML.load(match["front"])
    except Exception:  # noqa: BLE001
        return None
    if not isinstance(front, dict) or front.get("type") != found["kind"]:
        return None
    return match, cast("str", found["kind"]), cast("dict[str, object]", front)


def _notes(root: Path) -> list[Path]:
    rels = {p: p.relative_to(root) for p in root.rglob("*.md")}
    return sorted(p for p, rel in rels.items() if not any(part.startswith(".") for part in rel.parts) and not is_attachment(rel))


def _relink_all(root: Path, say: Callable[[str], None]) -> None:
    notes = _notes(root)
    cited = _observation_records(notes)
    moved: dict[str, int] = {}
    followed: dict[str, int] = {}
    for path in notes:
        try:
            text = path.read_bytes().decode("utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        read = _judgement(text)
        if read is None:
            continue
        match, kind, held = read
        values = _values(held.get("derived_from"))
        strays = [v for v in values if (found := _LINK.match(v.strip())) is not None and found["kind"] not in RECORD_KINDS]
        if not strays:
            continue
        kept = [v for v in values if v not in strays]
        brought = _followed(strays, kept, cited)
        related = _values(held.get("related"))
        related += [v for v in strays if v not in related]
        front = _set_key(match["front"], "derived_from", [*kept, *brought])
        front = _set_key(front, "related", related)
        atomic_write_text(path, f"{text[: match.start('front')]}{front}{text[match.end('front') :]}")
        moved[kind] = moved.get(kind, 0) + len(strays)
        followed[kind] = followed.get(kind, 0) + len(brought)
    if moved:
        say(
            f"moved {sum(moved.values())} derived_from link(s) that name no record to related, where the link is kept "
            f"({_per_kind(moved)}); followed {sum(followed.values())} record(s) in from the observations they pointed at "
            f"({_per_kind(followed)})"
        )


def _per_kind(counts: dict[str, int]) -> str:
    return ", ".join(f"{n} {kind}(s)" for kind, n in sorted(counts.items())) or "none"


def _followed(strays: list[str], kept: list[str], cited: dict[str, list[str]]) -> list[str]:
    out: list[str] = []
    for stray in strays:
        found = _LINK.match(stray.strip())
        if found is None or found["kind"] != "observation":
            continue
        out.extend(v for v in cited.get(found["id"], []) if v not in kept and v not in out)
    return out


def _observation_records(notes: list[Path]) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for path in notes:
        try:
            text = path.read_bytes().decode("utf-8")
        except (OSError, UnicodeDecodeError):
            text = ""
        read = _judgement(text, {"observation"})
        if read is not None:
            links = _values(read[2].get("derived_from"))
            out[path.stem] = [v for v in links if (m := _LINK.match(v.strip())) is not None and m["kind"] in RECORD_KINDS]
    return out


def _values(held: object) -> list[str]:
    if isinstance(held, list):
        return [v for v in cast("list[object]", held) if isinstance(v, str)]
    return [held] if isinstance(held, str) and held.strip() else []


def _set_key(front: str, key: str, values: list[str]) -> str:
    newline = "\r\n" if "\r\n" in front else "\n"
    lines = front.split(newline)
    start = next((i for i, line in enumerate(lines) if line.startswith(f"{key}:")), None)
    entry = [f"{key}: [{', '.join(_quoted(v) for v in values)}]"] if values else []
    if start is None:
        return newline.join([*lines, *entry])
    end = start + 1
    while end < len(lines) and (lines[end][:1] in {" ", "\t"} or lines[end].startswith("- ")):
        end += 1
    return newline.join([*lines[:start], *entry, *lines[end:]])


def _quoted(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


__all__ = ["REQUIRES", "migrate_provenance"]
