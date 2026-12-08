"""What one migration run changed, counted so the report is one sentence per step."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from pathlib import Path


@dataclass
class Tally:
    """What one run changed, counted so the report is one sentence per step."""

    retyped: int = 0
    relinked: int = 0
    folders: int = 0
    kind_files: int = 0
    renamed_in_entities: dict[str, int] = field(default_factory=dict)
    renamed_in_ontology: set[str] = field(default_factory=set)
    notes: list[str] = field(default_factory=list)
    owner_decisions: list[Path] = field(default_factory=list)
    to_review: list[str] = field(default_factory=list)
    children_inverted: set[str] = field(default_factory=set)
    decided_by_refreshed: bool = False
