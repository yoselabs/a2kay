"""Ontology schema dataclasses — shared by ontology router, validation, and entity router.

A ``KindSchema`` is the canonical in-memory shape of a registered kind. The
ontology router persists these to YAML and reloads on startup; validation
consumes them; the entity router uses them to resolve file paths.

Schema rules live in one place so drift between persistence, validation, and
write paths is impossible. Per ADR 0012 D8.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

Severity = Literal["warn", "block"]
CheckName = Literal[
    "required_field",
    "type_coerce",
    "broken_ref",
    "required_relation",
    "schema_drift",
    "frontmatter_parse",
]


WidgetHint = Literal["text", "textarea", "date", "select", "entity_ref", "bool", "number"]


@dataclass(frozen=True)
class FieldSpec:
    """Declared frontmatter field on a kind.

    ``description`` and ``widget_hint`` are descriptive form metadata (ADR 0022)
    consumed by the deferred UI to render entity-edit forms. They have no v0.1
    validation or storage effect; they only round-trip through ``ontology.describe``.
    """

    name: str
    type: str = "string"  # "string" | "int" | "list[string]" | "bool" | "datetime"
    required: bool = False
    description: str | None = None
    widget_hint: WidgetHint | None = None


@dataclass(frozen=True)
class RelationSpec:
    """A named relation between this kind and another."""

    name: str
    kind: str | None = None  # None means "any kind"
    cardinality: str = "0..n"  # "1", "0..1", "0..n", "1..n"


@dataclass(frozen=True)
class KindSchema:
    """Full in-memory shape of an ontology kind."""

    name: str
    file_pattern: str
    template: str | None = None
    fields: tuple[FieldSpec, ...] = ()
    required_relations: tuple[RelationSpec, ...] = ()
    allowed_relations: tuple[RelationSpec, ...] = ()
    on_create_emit: tuple[str, ...] = ()
    allowed_conversions: tuple[str, ...] = ()
    cardinality_per_instance: int | None = None
    cardinality_per_instance_per_parent: int | None = None
    validation_overrides: dict[CheckName, Severity] = field(default_factory=dict)
    ignore_as_extraction_target: bool = False
    # Descriptive form metadata (ADR 0022): ordered field names the deferred UI
    # uses to lay out an entity-edit form. No v0.1 validation/storage effect.
    display_priority: tuple[str, ...] = ()
