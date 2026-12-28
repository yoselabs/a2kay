from __future__ import annotations

from typing import TYPE_CHECKING

from a2kay.services.graph.store import Predicate

if TYPE_CHECKING:
    from collections.abc import Mapping

    from a2kay.core.entity import Entity
    from a2kay.core.sensitivity import Visibility
    from a2kay.services.graph.store import GraphReads

KINDS = frozenset({"person", "org", "project"})
CAP = 5
THIN_BODY = 80

INTERVIEW = (
    "ask the owner: it is new and holds little more than a title. In one message for all the new ones, ask about 3 angles that fit "
    "the kind (tie to you; to others and your work; your view; context), skip what is known; "
    "file an ask when no human is live"
)

_CONVERSATION = "conversation"
_PARTICIPANTS = "participants"


def new_entity_warnings(
    entity: Entity,
    sent: Mapping[str, object],
    sent_body: str | None,
    graph: GraphReads,
    *,
    visibility: Visibility,
) -> list[str]:
    if entity.type not in KINDS:
        return []
    out = [INTERVIEW] if _bare(sent, sent_body) else []
    related = _related(entity, graph, visibility=visibility)
    return [*out, *related]


def _bare(sent: Mapping[str, object], sent_body: str | None) -> bool:
    return len((sent_body or "").strip()) < THIN_BODY and not any(name != "title" for name in sent)


def _names(entity: Entity) -> list[str]:
    aliases = entity.fields.get("aliases")
    values: list[object] = [entity.title, *(aliases if isinstance(aliases, (list, tuple, set, frozenset)) else ())]
    return sorted({v.strip() for v in values if isinstance(v, str) and v.strip()})


def _related(entity: Entity, graph: GraphReads, *, visibility: Visibility) -> list[str]:
    names = _names(entity)
    if not names:
        return []
    mine = str(entity.ref)
    talked: set[str] = set()
    for name in names:
        talked |= graph.match_uris(type_=_CONVERSATION, predicates=[Predicate(_PARTICIPANTS, "=", "text", name)], visibility=visibility)
    talked.discard(mine)
    twins = {n.uri: n for name in names for n in graph.nodes_named(name, visibility=visibility) if n.type == entity.type and n.uri != mine}
    spoken = [n.anchor for n in graph.nodes_at_uris(sorted(talked), visibility=visibility)]
    written = [twins[u].anchor for u in sorted(twins)]
    if not spoken and not written:
        return []
    return [_line(names[0], sorted(spoken), written)]


def _line(name: str, spoken: list[str], written: list[str]) -> str:
    parts = [part for part in (_group("conversations", spoken), _group("same name", written)) if part]
    return (
        f"possibly related to {name!r}: {'; '.join(parts)}. Link the clear ones (a cheap subagent can judge the unclear); "
        "two people with one name are the owner's call, link neither"
    )


def _group(label: str, refs: list[str]) -> str:
    if not refs:
        return ""
    more = f" +{len(refs) - CAP} more" if len(refs) > CAP else ""
    return f"{label} ({', '.join(refs[:CAP])}{more})"
