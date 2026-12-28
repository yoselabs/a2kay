from __future__ import annotations

from typing import TYPE_CHECKING

from a2kay.core.plugin_groups import plugin_groups
from a2kay.core.schema import children_of
from a2kay.core.sensitivity import FULL, level_of
from a2kay.services.asks import open_asks
from a2kay.services.discovery.skills import active_skills
from a2kay.services.graph.inline_index import inline_fields
from a2kay.vaultfiles.walk import iter_indexable
from a2kay.wire.models import (
    AskLine,
    AsksSection,
    GroupLine,
    InlineCount,
    SkillLine,
    SkillsSection,
    StatsSection,
    TypeLine,
    TypeStructure,
)

if TYPE_CHECKING:
    from collections.abc import Callable

    from a2kay.core.sensitivity import Visibility
    from a2kay.core.vault.layout import VaultLayout
    from a2kay.services.graph.store import GraphReads
    from a2kay.services.ontology_store import OntologyStore
    from a2kay.wire.models import ModelBudgetSummary


LIVE = "live"
OPEN = "open"

OTHER_GROUP = "other"

FIND_FIRST = (
    "File under a project, person or org found with find(type=…, text=…); never guess a ref. A summary omits a field at its kind's default."
)
NEXT = "Before creating: intro(kinds=[a,b]); a refusal names its fix. Batch: items= (writes), queries= (find), refs= (read)."


def groups_section(ontology: OntologyStore) -> list[GroupLine]:
    about = plugin_groups(ontology.installed_plugins())
    members: dict[str, list[str]] = {}
    for name in sorted(ontology.schemas):
        members.setdefault(ontology.schemas[name].group or OTHER_GROUP, []).append(name)
    order = [g for g in about if g in members]
    order += sorted(g for g in members if g not in about and g != OTHER_GROUP)
    order += [OTHER_GROUP] if OTHER_GROUP in members else []
    return [GroupLine(group=g, about=about.get(g), kinds=" ".join(members[g])) for g in order]


def unindexed_files(layout: VaultLayout, graph: GraphReads) -> int:
    placed = {n.path for n in graph.all_nodes(visibility=FULL) if n.path}
    vault = layout.vault_root
    return sum(1 for path in iter_indexable(vault) if path.relative_to(vault).as_posix() not in placed)


def skills_section(graph: GraphReads, *, visibility: Visibility = FULL) -> SkillsSection:
    lines = [SkillLine(name=s.name, description=s.description) for s in active_skills(graph, visibility=visibility)]
    return SkillsSection(skills=lines, total=len(lines))


def ontology_section(ontology: OntologyStore, *, detail: bool = False) -> list[TypeLine]:
    lines: list[TypeLine] = []
    for s in ontology.schemas.values():
        line = TypeLine(name=s.name, when_to_use=s.when_to_use)
        if detail:
            line.structure = TypeStructure(
                shape=s.shape,
                composition=children_of(s.name, ontology.schemas.values()),
            )
        lines.append(line)
    return lines


def catalogue_section(ontology: OntologyStore, graph: GraphReads, *, detail: bool = False, visibility: Visibility) -> list[TypeLine]:
    counts: dict[str, int] = {}
    for n in graph.all_nodes(visibility=visibility):
        counts[n.type] = counts.get(n.type, 0) + 1
    lines = ontology_section(ontology, detail=detail)
    for line in lines:
        line.count = counts.get(line.name, 0)
        schema = ontology.schemas.get(line.name)
        items = [
            InlineCount(field=f.name, kind=str(f.node_kind), count=counts.get(str(f.node_kind), 0))
            for f in inline_fields(schema)
            if counts.get(str(f.node_kind))
        ]
        line.items = items or None
    return lines


def asks_section(
    graph: GraphReads, *, max_entities: int | None = 5, detail: bool = False, visibility: Visibility = FULL
) -> AsksSection | None:
    asks = open_asks(graph, visibility=visibility)
    if not asks:
        return None
    if not detail:
        return AsksSection(total=len(asks))
    lines = [AskLine(id=a.id, question=a.question, about=a.about, asked_by=a.asked_by) for a in asks[:max_entities]]
    return AsksSection(asks=lines, shown=len(lines), total=len(asks))


def stats_section(
    layout: VaultLayout,
    graph: GraphReads,
    *,
    visibility: Visibility,
    model_budget: Callable[[], ModelBudgetSummary | None] = lambda: None,
) -> StatsSection:
    shown = 0
    inline = 0
    withheld: dict[str, int] = {}
    for n in graph.all_nodes(visibility=FULL):
        level = level_of(n.sensitivity_eff)
        if n.derived_from is not None:
            inline += level is None or visibility.admits(level)
            continue
        if level is None or visibility.admits(level):
            shown += 1
        else:
            withheld[level] = withheld.get(level, 0) + 1
    return StatsSection(
        nodes_total=shown,
        inline_items=inline or None,
        broken_refs=len(graph.broken_refs_seen(visibility=visibility)),
        unindexed_files=unindexed_files(layout, graph),
        sensitive=withheld or None,
        model_budget=model_budget(),
    )
