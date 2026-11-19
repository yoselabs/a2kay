"""The active skills of the vault: the ``skill`` entities an agent is offered (ADR 0089).

A skill is an entity like any other, written and edited over MCP; this module reads the ones that are served, off the
graph index (``description``, ``requires`` and ``status`` are node properties), so listing skills opens no file.
Only ``active`` skills are served: ``draft`` holds one back and ``retired`` ends it. Every surface that offers skills
(``intro(view="skills")`` now, ``skill://`` resources later) reads this one list.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from a2kay.core.sensitivity import FULL, Visibility

if TYPE_CHECKING:
    from a2kay.services.graph_store import GraphReads

SKILL_KIND = "skill"

#: More skills than anyone keeps; a listing is read by an agent.
_SCAN_LIMIT = 10_000


@dataclass(frozen=True)
class ActiveSkill:
    """One served skill: its name (the id), what an agent sees in a list, and what it needs from the client."""

    name: str
    description: str | None
    requires: list[str]


def active_skills(graph: GraphReads, *, visibility: Visibility = FULL) -> list[ActiveSkill]:
    """Every ``active`` skill the caller may see, by name."""
    found: list[ActiveSkill] = []
    for node in graph.query_nodes(type_=SKILL_KIND, limit=_SCAN_LIMIT):
        if not visibility.admits(node.sensitivity_eff):
            continue
        props = graph.props_for(node.uri)
        if props.get("status", ["active"])[0] != "active":
            continue
        description = props.get("description") or [None]
        found.append(ActiveSkill(name=node.id, description=description[0], requires=props.get("requires", [])))
    return sorted(found, key=lambda skill: skill.name)
