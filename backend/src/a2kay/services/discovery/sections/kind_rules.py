from __future__ import annotations

from typing import TYPE_CHECKING

from a2kay.core.schema import PROVENANCE_FIELDS, EntityType
from a2kay.wire.models import (
    KindBody,
    KindField,
)

if TYPE_CHECKING:
    from a2kay.core.schema import FieldSpec


_ID_RULES: dict[str, str] = {
    "number": "number: minted (the highest of the kind plus one) when a create names none",
    "slug": "slug (lowercase words and hyphens): minted from the title when a create names none",
    "date": "date YYYY-MM-DD: minted from {time} when a create names none",
    "instant": "instant YYYY-MM-DD_HH-MM-SSZ (UTC): minted from {time} when a create names none; nothing else goes in it",
    "given": "given: a create names it",
}


def id_rule(schema: EntityType) -> str:
    return _ID_RULES[schema.id.type].format(time=" or ".join(schema.time_fields) or "the date")


def placement_rule(schema: EntityType) -> str:
    rule = schema.file_pattern
    if schema.root_pattern is not None:
        rule += f"; with no parent: {schema.root_pattern}"
    elif "{parent_path}" in schema.file_pattern:
        rule += f"; a create names a parent ({' or '.join(schema.parents)})"
    return rule


def body_rule(schema: EntityType) -> KindBody:
    empty = [rule.state() for rule in schema.conditions if rule.body == "optional"]
    return KindBody(policy=schema.body_policy, empty_when=empty or None)


def required_when(schema: EntityType, field: str) -> list[str] | None:
    return [rule.describe() for rule in schema.conditions if field in rule.require] or None


def condition_rules(schema: EntityType) -> list[str]:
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
    return [
        *(f"exactly one of {', '.join(r.fields)}" for r in schema.exactly_one),
        *(f"at least one of {', '.join(r.fields)}" for r in schema.any_of),
        *(f"at most one of {', '.join(r.fields)}" for r in schema.at_most_one),
        *anchor_lines(schema),
    ]


def anchor_lines(schema: EntityType) -> list[str]:
    if not schema.anchors:
        return []
    if schema.anchors == PROVENANCE_FIELDS:
        return [f"exactly one of {', '.join(PROVENANCE_FIELDS)}"]
    return [f"at least one of {', '.join(schema.anchors)}; not both {' and '.join(PROVENANCE_FIELDS)}"]


ATTACH_RULE = (
    'create or update with attach={local_file: <path on this host>, name?, media_type?, role?}; read it with attachment(format="text")'
)


def field_definition(spec: FieldSpec, *, required_when: list[str] | None = None) -> KindField:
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


ESCAPE_FIELDS = frozenset({"shadows"})

BASE = "base"
