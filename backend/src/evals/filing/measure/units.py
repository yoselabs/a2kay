from __future__ import annotations

import re
from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from evals.filing import Unit
    from evals.filing.measure.vault import Entity


@dataclass
class UnitResult:
    unit: str
    entity: str | None
    kind: str | None
    right_kind: bool
    tolerated: bool
    right_attribution: bool | None


def pair_units(units: list[Unit], new: list[Entity]) -> list[UnitResult]:
    scored: list[tuple[int, int, int]] = []
    for u, unit in enumerate(units):
        patterns = [re.compile(p, re.IGNORECASE) for p in unit["match"]]
        for e, ent in enumerate(new):
            score = sum(2 * bool(p.search(ent.title)) + bool(p.search(ent.body)) for p in patterns)
            if score:
                scored.append((score, u, e))
    paired: dict[int, int] = {}
    taken: set[int] = set()
    for _score, u, e in sorted(scored, key=lambda t: (-t[0], t[1], t[2])):
        if u not in paired and e not in taken:
            paired[u] = e
            taken.add(e)
    return [_unit_result(unit, new[paired[u]] if u in paired else None) for u, unit in enumerate(units)]


def _unit_result(unit: Unit, ent: Entity | None) -> UnitResult:
    allowed = unit.get("attributed_to", [])
    attributed = None
    if ent and allowed and ent.type == "observation":
        attributed = bool({r.split("/", 1)[-1] for r in ent.links("attributed_to")} & set(allowed))
    return UnitResult(
        unit["id"],
        ent.ref if ent else None,
        ent.type if ent else None,
        bool(ent and ent.type in unit.get("kinds", [])),
        bool(ent and ent.type in unit.get("tolerated", [])),
        attributed,
    )
