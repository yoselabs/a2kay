"""A judgement names its record or says it is lost (ADR 0065 item 7, vault format 7): a step of ``a2kay migrate``.

The kinds ``decision``, ``question``, ``assessment`` and ``option`` refuse a write that names no record
(``derived_from``), gives no ``evidence`` where the kind has it, and says no ``source_lost``. A vault written before
that rule holds such files, and each would be refused on its next write. This step stamps
``source_lost: "predates provenance fields (format 7)"`` on each one the rule would refuse, so the doctor lists them
as one count to work down (``provenance_predates``) and no old entity is refused.

It touches nothing else: no observation (ADR 0062 names those, it does not stamp them), no entity that already
passes. The stamp is one line added before the closing ``---``; every other byte of the file stays, so comments,
key order, line endings and the body are the author's. One that already holds an empty ``source_lost`` key is
reported, not given a second key.
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING, Any, cast

from any_frontmatter import round_trip_yaml
from atomic_io import atomic_write_text
from lean_wire import is_empty

from a2kay.core.vault_format import PREDATES_PROVENANCE
from a2kay.core.vault_paths import is_attachment

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

    from a2kay.core.layout import VaultLayout

#: What each kind must hold one of; the rule is the kind's ``any_of`` in the kernel ontology.
REQUIRES: dict[str, tuple[str, ...]] = {
    "decision": ("derived_from", "source_lost"),
    "question": ("derived_from", "source_lost"),
    "assessment": ("evidence", "derived_from", "source_lost"),
    "option": ("evidence", "derived_from", "source_lost"),
}
_YAML = round_trip_yaml()
_FRONT = re.compile(r"\A---[ \t]*\r?\n(?P<front>.*?)\r?\n---[ \t]*(?:\r?\n|\Z)", re.DOTALL)
_TYPE = re.compile(r"^type:[ \t]*['\"]?(?P<kind>[a-z_]+)['\"]?[ \t]*$", re.MULTILINE)


def migrate_provenance(layout: VaultLayout, say: Callable[[str], None]) -> None:
    """Stamp ``source_lost`` on each judgement of the vault at ``layout`` that the provenance rule would refuse."""
    root = layout.vault_root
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
    """Add the stamp to the note at ``path`` when its kind's rule would refuse it; the kind stamped, else ``None``."""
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


def _judgement(text: str) -> tuple[re.Match[str], str, dict[str, Any]] | None:
    """The front matter match, kind and fields of a note that is a decision, question, assessment or option."""
    match = _FRONT.match(text)
    found = _TYPE.search(match["front"]) if match is not None else None
    if match is None or found is None or found["kind"] not in REQUIRES:
        return None
    try:
        front = _YAML.load(match["front"])
    except Exception:  # noqa: BLE001 — a note this cannot read is the doctor's finding, not this step's
        return None
    if not isinstance(front, dict) or front.get("type") != found["kind"]:
        return None
    return match, cast("str", found["kind"]), cast("dict[str, Any]", front)


def _notes(root: Path) -> list[Path]:
    rels = {p: p.relative_to(root) for p in root.rglob("*.md")}
    return sorted(p for p, rel in rels.items() if not any(part.startswith(".") for part in rel.parts) and not is_attachment(rel))


__all__ = ["REQUIRES", "migrate_provenance"]
