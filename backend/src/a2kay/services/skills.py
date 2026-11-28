"""The active skills of the vault: the ``skill`` entities an agent is offered (ADR 0091).

A skill is an entity like any other, written and edited over MCP; this module reads the ones that are served, off the
graph index (``description`` and ``status`` are node properties), so listing skills opens no file.
Only ``active`` skills are listed: ``draft`` (the default) holds one back and ``retired`` ends it.
``find`` returns every status. Every surface that offers skills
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
    """One served skill: its name (the id) and what an agent sees beside it."""

    name: str
    description: str | None


def active_skills(graph: GraphReads, *, visibility: Visibility = FULL) -> list[ActiveSkill]:
    """Every ``active`` skill the caller may see, by name."""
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
