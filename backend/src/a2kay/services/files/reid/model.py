"""The plan a rename pass makes, and what one scan of the vault saw."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from a2kay.services.files.placement import RETIRED_IDS

if TYPE_CHECKING:
    from collections.abc import Mapping
    from pathlib import Path

    from a2kay.core.schema import EntityType


@dataclass(frozen=True)
class Move:
    """One thing that changes place: an entity's file (or its folder), or its attachments folder."""

    old: str
    new: str
    what: str = "file"


@dataclass
class ReidPlan:
    """What a rename pass will do, decided and checked, nothing written yet."""

    #: ``type/old -> type/new``, the pairs that will be renamed (canonical ids).
    renames: dict[str, str] = field(default_factory=dict)
    #: Pairs whose old id is gone and whose new id is live: a previous run did them.
    done: list[str] = field(default_factory=list)
    moves: list[Move] = field(default_factory=list)
    #: Vault-relative file -> how many references in it change (its path before the moves).
    rewrites: dict[str, int] = field(default_factory=dict)
    #: ``type/new`` -> the old ids it takes as aliases, because a note links them bare.
    aliases: dict[str, list[str]] = field(default_factory=dict)
    #: File text to write, by vault-relative path before the moves.
    texts: dict[str, str] = field(default_factory=dict)
    retired: dict[str, int | list[str]] | None = None
    #: ``(type/old, its file before the move, its file after, type/new)`` for each rename.
    entities: list[tuple[str, str, str, str]] = field(default_factory=list)

    @property
    def changes_anything(self) -> bool:
        return bool(self.renames or self.texts)

    def report(self) -> list[str]:
        """The plan as lines a person reads: renames, moves, rewrite counts, aliases, retirements."""
        lines = [f"{len(self.renames)} id(s) to rename, {len(self.done)} already done"]
        lines += [f"rename {old} -> {new}" for old, new in sorted(self.renames.items())]
        lines += [f"move {m.old} -> {m.new}" + ("" if m.what == "file" else f" ({m.what})") for m in self.moves]
        lines += [
            f"rewrite {rel}: {count} reference(s)" if count else f"rewrite {rel}: its own id and aliases"
            for rel, count in sorted(self.rewrites.items())
        ]
        lines += [f"alias {ref}: {', '.join(olds)} (linked bare)" for ref, olds in sorted(self.aliases.items())]
        if self.retired is not None:
            lines.append(f"retire {len(self.renames)} old id(s) in {RETIRED_IDS}")
        return lines


@dataclass
class Found:
    """An entity file as the scan saw it."""

    rel: str
    type: str
    id: str
    captures: dict[str, str]
    title: str | None
    has_fm_id: bool
    aliases: list[str]


@dataclass
class Vault:
    """What one scan saw: every note's text, every entity, and the kinds that place them."""

    root: Path
    schemas: Mapping[str, EntityType]
    texts: dict[str, str]
    found: dict[str, Found]
