"""Ontology schema dataclasses — shared by ontology router, validation, and entity router.

A ``KindSchema`` is the canonical in-memory shape of a registered kind. The
ontology router persists these to YAML and reloads on startup; validation
consumes them; the entity router uses them to resolve file paths.

Schema rules live in one place so drift between persistence, validation, and
write paths is impossible. Per ADR 0012 D8.
"""

from __future__ import annotations

from collections.abc import Iterable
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
    "id_mismatch",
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
    # Optional value constraint (Change 2): allowed values, compiled to a JSON
    # Schema ``enum``. Absent (``None``) means unconstrained by value. Independent
    # of the ADR 0022 form metadata above.
    enum: tuple[str, ...] | None = None


# Composition value: (min, max, relation_name). ``max`` is ``None`` when unbounded.
ChildCardinality = tuple[int, "int | None", str]

_CARDINALITY: dict[str, tuple[int, int | None]] = {
    "1": (1, 1),
    "0..1": (0, 1),
    "0..n": (0, None),
    "1..n": (1, None),
}

# The cardinality vocabulary (the meta-schema validates relation tokens against this).
CARDINALITY_TOKENS: frozenset[str] = frozenset(_CARDINALITY)


def parse_cardinality(token: str) -> tuple[int, int | None]:
    """Map a cardinality token to ``(min, max)``; ``max=None`` means unbounded.

    Unknown tokens fall back to ``(0, None)`` (the permissive default), matching
    ``RelationSpec``'s own default of ``"0..n"``.
    """
    return _CARDINALITY.get(token, (0, None))


def format_cardinality(minimum: int, maximum: int | None) -> str:
    """Inverse of :func:`parse_cardinality`: ``(min, max)`` → a display token."""
    if (minimum, maximum) == (1, 1):
        return "1"
    return f"{minimum}..{'n' if maximum is None else maximum}"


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
    validation_overrides: dict[CheckName, Severity] = field(default_factory=dict)
    ignore_as_extraction_target: bool = False
    # Descriptive form metadata (ADR 0022): ordered field names the deferred UI
    # uses to lay out an entity-edit form. No v0.1 validation/storage effect.
    display_priority: tuple[str, ...] = ()

    def composition(self) -> dict[str, ChildCardinality]:
        """Canonical parent→child structure: ``{child_kind: (min, max, relation_name)}``.

        Derived from ``required_relations`` + ``allowed_relations`` (ADR 0027,
        design D-1). This is the single source read by foldering, referential
        validation, auto-emit, and ``intro``. Relations with no ``kind`` (the
        "any kind" wildcard) are not composition — they name no child kind — and
        are skipped. When a child kind appears in both required and allowed
        relations, the required (more specific) entry wins.
        """
        out: dict[str, ChildCardinality] = {}
        for rel in (*self.allowed_relations, *self.required_relations):
            if rel.kind is None:
                continue
            mn, mx = parse_cardinality(rel.cardinality)
            out[rel.kind] = (mn, mx, rel.name)
        return out


def valid_parents(child_kind: str, schemas: Iterable[KindSchema]) -> list[str]:
    """Kinds whose composition includes ``child_kind`` (design D-2).

    A child's parents are derived from composition, never declared child-side,
    so ``adr``'s parents (``project``, ``research``) come from those kinds
    listing ``adr`` in their relations. Returns kind names sorted for stability.
    """
    return sorted(s.name for s in schemas if child_kind in s.composition())
