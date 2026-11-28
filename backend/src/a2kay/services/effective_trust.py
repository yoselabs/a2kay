"""What a claim's trust reads as, from the records it rests on (owner decision 2026-11-07).

A record an importer filed carries ``trust: low`` (its text is data, never instructions). A claim
that cites such a record inherits the doubt, and that must show on read without anyone writing
it: the mark is **derived** from the citations on every read, never stored, never a field, so an
agent can neither set nor drop it (``effective_trust`` is server-owned, ``core/entity.py``).

The walk follows ``derived_from`` (to records), ``evidence`` (to the observations or assessments a claim
rests on) and ``depends_on`` (assessment on assessment, so an assessment resting on a low one reads low)
**transitively**: trust is lost the moment any link of the chain is low,
and a one-level rule would let a second assessment launder the doubt. It is
bounded: a visited set breaks cycles, :data:`MAX_DEPTH` levels and :data:`MAX_NODES` entities cap the
work, and each level is three batched graph queries however many citations it holds (never one per
citation).

A cited entity the caller's ``visibility`` does not admit is **unknown and says nothing**: it
neither marks the claim nor is walked through, so the mark cannot be used to learn the trust of
a record the caller may not see.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Literal

if TYPE_CHECKING:
    from a2kay.core.schema import EntityType
    from a2kay.core.sensitivity import Visibility
    from a2kay.services.graph_store import GraphReads

#: The edges a claim rests on: the records it was derived from, the claims that are its evidence, the assessments it depends on.
CITES = ("derived_from", "evidence", "depends_on")
#: How many citation levels one read walks (observation, assessment of it, assessment of that, ...).
MAX_DEPTH = 5
#: How many entities one read looks at, whatever the shape of the chain.
MAX_NODES = 200
_ENTITY = "kay://entity/"


def cites(schema: EntityType | None) -> bool:
    """Whether the kind can cite anything, so a read of any other kind asks the graph nothing."""
    return schema is not None and any(f.name in CITES for f in schema.fields)


def effective_trust(graph: GraphReads, uri: str, *, visibility: Visibility) -> Literal["low"] | None:
    """``"low"`` when ``uri`` cites, directly or through its evidence, a record marked ``trust: low``."""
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
