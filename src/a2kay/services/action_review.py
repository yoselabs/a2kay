"""Owner review of one minutes line, retaining its immutable task origin (ADR 0075)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from a2kay.core.action_items import ActionItem, ReviewDecision, parse_section
from a2kay.core.link import Link, parse_link
from a2kay.core.sections import section
from a2kay.core.sensitivity import require_visible
from a2kay.core.typed_errors import InvalidArgumentError
from a2kay.services.action_source import action_origin
from a2kay.services.entity_view import entity_level

if TYPE_CHECKING:
    from collections.abc import Mapping

    from a2kay.core.entity import Entity
    from a2kay.core.schema import EntityType
    from a2kay.core.sensitivity import Visibility
    from a2kay.services.entity_store import EntityStore
    from a2kay.services.graph_store import GraphReads


@dataclass(frozen=True)
class ReviewedAction:
    """The conversation after review and the task it created or recovered."""

    conversation: Entity
    task: Entity | None
    changed: bool
    created: bool = False


def _excerpt(record: Link | None, quote: str, at: str | None) -> dict[str, Any]:
    """What the minutes line says and where in the call's note it stands; ``at`` is left out when the line is not found."""
    return {"record": record, "quote": quote, **({"at": at} if at is not None else {})}


def refuse_review_fields(kind: str, fields: Mapping[str, Any]) -> None:
    """Only review writes decisions and immutable provenance; ordinary edits cannot forge them."""
    protected = {"conversation": "actions_reviewed", "task": "source_action"}.get(kind)
    if protected is not None and protected in fields:
        msg = f"{protected} is written by review, never by create or update"
        raise InvalidArgumentError(msg, hint="review the action item after the owner confirms its decision")


def source_line(body: str, heading: str, key: str) -> ActionItem:
    """Select a freshly parsed line by normalized identity; conflicting duplicates are refused."""
    text = section(body, heading)
    if text is None:
        msg = "the conversation has no Action items section"
        raise InvalidArgumentError(msg)
    parsed = parse_section(text)
    if parsed.unparsed:
        msg = "repair the unparsed Action items lines before reviewing them"
        raise InvalidArgumentError(msg)
    matches = [item for item in parsed.items if item.key == key]
    if not matches:
        msg = "the action item no longer exists; read the current candidates"
        raise InvalidArgumentError(msg)
    variants = {(item.owner, item.due, item.state) for item in matches}
    if len(variants) > 1:
        msg = "conflicting action items share this line key; clarify their wording before review"
        raise InvalidArgumentError(msg)
    return min(matches, key=lambda item: item.quote)


def originating_task(store: EntityStore, conversation: str, key: str) -> Entity | None:
    """Source files, rather than a mutable title or a timed create fingerprint, establish uniqueness."""
    found = [task for task in store.recover_entities("task") if action_origin(task) == (conversation, key)]
    if len(found) > 1:
        msg = "multiple tasks claim this action item; repair their provenance before reviewing"
        raise InvalidArgumentError(msg)
    return found[0] if found else None


def line_position(body: str, heading: str, quote: str) -> str | None:
    """The 1-based line of ``quote`` under ``heading`` in the conversation body, as an excerpt ``at`` (``L5``)."""
    lines = body.splitlines()
    start = next((i for i, line in enumerate(lines) if line.strip().lstrip("#").strip().casefold() == heading.casefold()), -1)
    at = next((i for i in range(start + 1, len(lines)) if lines[i].strip() == quote), None)
    return None if at is None else f"L{at + 1}"


def review_action(
    store: EntityStore,
    conversation: Entity,
    *,
    heading: str,
    key: str,
    decision: ReviewDecision,
    version: str,
    trust: str | None,
    sensitivity: str | None,
    task_schema: EntityType,
    graph: GraphReads,
    visibility: Visibility,
) -> ReviewedAction:
    """Apply one review under the caller's write lock, task first so partial writes are recoverable."""
    item = source_line(conversation.body, heading, key)
    task = originating_task(store, conversation.ref.anchor, key)
    if task is not None:
        require_visible(entity_level(task, task_schema, graph), task.ref.anchor, visibility)
    created = False
    if decision in {"confirmed", "waiting"} and task is None:
        link = parse_link(f"[[{conversation.ref.anchor}]]", {"conversation"})
        fields: dict[str, Any] = {
            "title": item.text,
            "owed_by": item.owner,
            "derived_from": [link],
            "excerpts": [_excerpt(link, item.quote, line_position(conversation.body, heading, item.quote))],
        }
        if item.due is not None:
            fields["due"] = item.due
        if decision == "waiting":
            fields["waiting_on"] = item.owner
        if trust == "low":
            fields["trust"] = "low"
        if sensitivity is not None:
            fields["sensitivity"] = sensitivity
        task = store.create("task", fields=fields, body=item.quote).entity
        created = True
    saved = store.save(conversation.ref, fields={"actions_reviewed": {key: decision}}, if_version=version)
    return ReviewedAction(saved.entity, task, saved.changed or created, created)
