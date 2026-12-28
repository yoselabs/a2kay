from __future__ import annotations

from typing import TYPE_CHECKING, Literal

if TYPE_CHECKING:
    from a2kay.core.schema import EntityType
    from a2kay.core.sensitivity import Visibility
    from a2kay.services.graph.store import GraphReads

CITES = ("derived_from", "evidence", "depends_on")
MAX_DEPTH = 5
MAX_NODES = 200
_ENTITY = "kay://entity/"


def cites(schema: EntityType | None) -> bool:
    return schema is not None and any(f.name in CITES for f in schema.fields)


def effective_trust(graph: GraphReads, uri: str, *, visibility: Visibility) -> Literal["low"] | None:
    seen = {uri}
    frontier = [uri]
    for _ in range(MAX_DEPTH):
        cited = graph.field_values(frontier, (), CITES)
        targets = sorted({t for by_edge in cited.values() for ts in by_edge.values() for t in ts if t.startswith(_ENTITY)} - seen)
        targets = targets[: max(MAX_NODES - len(seen), 0)]
        levels = graph.levels(targets)
        shown = [t for t in targets if t in levels and visibility.admits(levels[t])]
        if any("low" in props.get("trust", ()) for props in graph.field_values(shown, ("trust",), ()).values()):
            return "low"
        seen.update(shown)
        frontier = shown
        if not frontier:
            break
    return None
