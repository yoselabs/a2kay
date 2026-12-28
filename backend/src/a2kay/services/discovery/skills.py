from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from a2kay.core.sensitivity import FULL, Visibility

if TYPE_CHECKING:
    from a2kay.services.graph.store import GraphReads

SKILL_KIND = "skill"

_SCAN_LIMIT = 10_000


@dataclass(frozen=True)
class ActiveSkill:
    """One served skill: its name (the id) and what an agent sees beside it."""

    name: str
    description: str | None


def active_skills(graph: GraphReads, *, visibility: Visibility = FULL) -> list[ActiveSkill]:
    found: list[ActiveSkill] = []
    for node in graph.query_nodes(type_=SKILL_KIND, limit=_SCAN_LIMIT):
        if not visibility.admits(node.sensitivity_eff):
            continue
        props = graph.props_for(node.uri)
        status = (props.get("status") or [None])[0]
        description = (props.get("description") or [None])[0]
        if status == "active":
            found.append(ActiveSkill(name=node.id, description=description))
    return sorted(found, key=lambda skill: skill.name)
