"""What the create of a person, an org or a project tells the agent: ask the owner, and link what already names it.

Two hints, both warnings on the create result, both said only when they have something to say (a2kay-s9ix):

* **interview** — the entity is thin: a title and at most a line of body. One constant line, so a batch of them
  says it once (the batch hoists a warning every written item carries). It names angles, not questions: the agent
  turns them into what suits the kind.
* **related** — conversations whose ``participants`` hold the name (or an alias), and texts that mention it, listed
  by ref and capped. The server finds them deterministically; the agent, with whatever model it chooses, links.
  The text search needs a built index and is skipped on a cold one, as the near-match search is.

The server calls no model and never refuses on this (ADR 0055): a hint is advice. A single create reads after its
write scope has closed; a batch runs its items inside one scope, so its hints are read under the lock. Measured
2026-11-18 on a 10-person batch with a warm index: no difference from the same batch without the hints (7.6 s against
7.9 s, both dominated by the batch's own commit).
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from a2kay.services.graph_store import Predicate

if TYPE_CHECKING:
    from collections.abc import Mapping

    from a2kay.core.entity import Entity
    from a2kay.core.sensitivity import Visibility
    from a2kay.services.graph_store import GraphReads
    from a2kay.services.retrieval import Retrieval

#: The kinds whose creation is the moment: the people, companies and projects the owner talks about.
KINDS = frozenset({"person", "org", "project"})
#: Refs listed per group before "+N more".
CAP = 5
#: A body shorter than this is a line, not a description. A project needs a body, so "title only" cannot say thin.
THIN_BODY = 80

#: Constant on purpose: a batch hoists a warning every written item carries (``CreateBatchResult.hoisting``).
INTERVIEW = (
    "ask the owner: it is new and holds little more than a title. In one message for all the new ones, ask about 3 angles that fit "
    "the kind (tie to you; to others and your work; your view; context), skip what is known; "
    "file an ask when no human is live"
)

_CONVERSATION = "conversation"
_PARTICIPANTS = "participants"


def new_entity_warnings(
    entity: Entity,
    sent: Mapping[str, Any],
    sent_body: str | None,
    graph: GraphReads,
    retrieval: Retrieval | None,
    *,
    visibility: Visibility,
) -> list[str]:
    """The interview hint and the related list a create of ``entity`` earns; none for any other kind.
    ``sent`` and ``sent_body`` are what the caller wrote, not what is stored: a stored entity carries defaults
    (a project's status) and a template body."""
    if entity.type not in KINDS:
        return []
    out = [INTERVIEW] if _bare(sent, sent_body) else []
    related = _related(entity, graph, retrieval, visibility=visibility)
    return [*out, *related]


def _bare(sent: Mapping[str, Any], sent_body: str | None) -> bool:
    """A title and at most a line of body: the caller wrote no field but the title."""
    return len((sent_body or "").strip()) < THIN_BODY and not any(name != "title" for name in sent)


def _names(entity: Entity) -> list[str]:
    aliases = entity.fields.get("aliases") or []
    values = [entity.title, *(aliases if isinstance(aliases, (list, tuple, set, frozenset)) else [])]
    return sorted({v.strip() for v in values if isinstance(v, str) and v.strip()})


def _related(entity: Entity, graph: GraphReads, retrieval: Retrieval | None, *, visibility: Visibility) -> list[str]:
    names = _names(entity)
    if not names:
        return []
    mine = str(entity.ref)
    talked: set[str] = set()
    for name in names:
        talked |= graph.match_uris(type_=_CONVERSATION, predicates=[Predicate(_PARTICIPANTS, "=", "text", name)], visibility=visibility)
    talked.discard(mine)
    texts: dict[str, None] = {}
    if retrieval is not None and retrieval.text_ready():
        for name in names:
            found = retrieval.search(name, CAP * 3, mode="lex", visibility=visibility).hits
            for hit in found:
                if hit.node_uri is not None and hit.node_uri != mine and hit.node_uri not in talked:
                    texts[hit.node_uri] = None
    anchors = {n.uri: n.anchor for n in graph.nodes_at_uris(sorted({*talked, *texts}), visibility=visibility)}
    spoken = [anchors[u] for u in sorted(talked) if u in anchors]
    written = [anchors[u] for u in texts if u in anchors]
    if not spoken and not written:
        return []
    return [_line(names[0], spoken, written)]


def _line(name: str, spoken: list[str], written: list[str]) -> str:
    parts = [part for part in (_group("conversations", spoken), _group("texts", written)) if part]
    return (
        f"possibly related to {name!r}: {'; '.join(parts)}. Link the clear ones (a cheap subagent can judge the unclear); "
        "two people with one name are the owner's call, link neither"
    )


def _group(label: str, refs: list[str]) -> str:
    if not refs:
        return ""
    more = f" +{len(refs) - CAP} more" if len(refs) > CAP else ""
    return f"{label} ({', '.join(refs[:CAP])}{more})"
