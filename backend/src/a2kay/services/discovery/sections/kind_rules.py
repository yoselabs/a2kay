"""The rules of one kind, each as the line ``intro(kinds=[…])`` says it: id, placement, body, conditions, fields."""

from __future__ import annotations

from typing import TYPE_CHECKING

from a2kay.core.schema import PROVENANCE_FIELDS, EntityType
from a2kay.wire.models import (
    KindBody,
    KindField,
)

if TYPE_CHECKING:
    from a2kay.core.schema import FieldSpec


#: What each id type is, and how a create that names none mints one (ADR 0050).
_ID_RULES: dict[str, str] = {
    "number": "number: minted (the highest of the kind plus one) when a create names none",
    "slug": "slug (lowercase words and hyphens): minted from the title when a create names none",
    "date": "date YYYY-MM-DD: minted from {time} when a create names none",
    "instant": "instant YYYY-MM-DD_HH-MM-SSZ (UTC): minted from {time} when a create names none; nothing else goes in it",
    "given": "given: a create names it",
}


def id_rule(schema: EntityType) -> str:
    """What an id of ``schema`` is and how it is minted, as ``intro(kinds=[…])`` says it."""
    return _ID_RULES[schema.id.type].format(time=" or ".join(schema.time_fields) or "the date")


def placement_rule(schema: EntityType) -> str:
    """Where an entity's file goes: its pattern, the root one, and whether a create needs a parent."""
    rule = schema.file_pattern
    if schema.root_pattern is not None:
        rule += f"; with no parent: {schema.root_pattern}"
    elif "{parent_path}" in schema.file_pattern:
        rule += f"; a create names a parent ({' or '.join(schema.parents)})"
    return rule


def body_rule(schema: EntityType) -> KindBody:
    """The body policy, and the states in which an expected body may stay empty."""
    empty = [rule.state() for rule in schema.conditions if rule.body == "optional"]
    return KindBody(policy=schema.body_policy, empty_when=empty or None)


def required_when(schema: EntityType, field: str) -> list[str] | None:
    """The states in which ``field`` is required though the kind does not require it always."""
    return [rule.describe() for rule in schema.conditions if field in rule.require] or None


def condition_rules(schema: EntityType) -> list[str]:
    """What the conditions ask beyond a required field: one of several fields, a body section, a value refused."""
    out: list[str] = []
    for rule in schema.conditions:
        when = rule.describe()
        if rule.require_one_of:
            out.append(f"when {when}: one of {', '.join(rule.require_one_of)} is required")
        if rule.require_section:
            out.append(f"when {when}: the body needs a `## {rule.require_section}` section")
        out.extend(f"when {when}: {name} may not be {', '.join(banned)}" for name, banned in rule.disallow.items())
    return out


def must_lines(schema: EntityType) -> list[str]:
    """What a write needs across several fields, one short line per rule (ADR 0062, 0065): the ``exactly_one``,
    ``any_of`` and ``at_most_one`` rules of the kind, which no field's ``required`` can say, and its anchored rule
    as one line."""
    return [
        *(f"exactly one of {', '.join(r.fields)}" for r in schema.exactly_one),
        *(f"at least one of {', '.join(r.fields)}" for r in schema.any_of),
        *(f"at most one of {', '.join(r.fields)}" for r in schema.at_most_one),
        *anchor_lines(schema),
    ]


def anchor_lines(schema: EntityType) -> list[str]:
    """The anchored rule of a kind (``EntityType.anchors``) in one line: when the anchors are the record and its
    loss, exactly one of them; with more, at least one, and still not both of the pair."""
    if not schema.anchors:
        return []
    if schema.anchors == PROVENANCE_FIELDS:
        return [f"exactly one of {', '.join(PROVENANCE_FIELDS)}"]
    return [f"at least one of {', '.join(schema.anchors)}; not both {' and '.join(PROVENANCE_FIELDS)}"]


#: How a file is attached to an entity, and how a binary one is read: the same for every kind,
#: because what projects is chosen by the file's format, never the kind (ADR 0054).
ATTACH_RULE = (
    'create or update with attach={local_file: <path on this host>, name?, media_type?, role?}; read it with attachment(format="text")'
)


def field_definition(spec: FieldSpec, *, required_when: list[str] | None = None) -> KindField:
    """One field with every part of its declaration (discovery-handshake, ontology-engine):
    what ``intro(kinds=[…])``, a field refusal and ``ontology describe`` show."""
    return KindField(
        name=spec.name,
        type=spec.type,
        required=spec.required,
        required_when=required_when,
        list=True if spec.is_list and not spec.is_set else None,
        set=True if spec.is_set else None,
        default=spec.default,
        enum=list(spec.allowed_values) if spec.allowed_values else None,
        classes={k: list(v) for k, v in spec.classes.items()} if spec.classes else None,
        one_of=spec.one_of,
        max_length=spec.max_length,
        inherited_from=BASE if spec.inherited else None,
        fields=[field_definition(f) for f in spec.fields] if spec.fields else None,
    )


#: Escape fields a refusal names at the moment they are needed (``shadows``, ADR 0072): every kind has
#: them, no kind's contract spends bytes on them (the per-kind budget is 5,400 B). ``no_excerpt`` is not one: only the kinds that
#: enforce excerpts declare it, and their contract lists it beside ``excerpts``.
ESCAPE_FIELDS = frozenset({"shadows"})

#: Where an inherited field comes from: the core ``base`` definition every kind inherits.
BASE = "base"
