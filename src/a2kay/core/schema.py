"""Ontology schema dataclasses — shared by ontology router, validation, and entity router.

A ``KindSchema`` is the canonical in-memory shape of a registered kind. The
ontology router persists these to YAML and reloads on startup; validation
consumes them; the entity router uses them to resolve file paths.

Schema rules live in one place so drift between persistence, validation, and
write paths is impossible. Per ADR 0012 D8.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any, Literal

Severity = Literal["warn", "block"]
CheckName = Literal[
    "required_field",
    "type_coerce",
    "broken_ref",
    "required_relation",
    "schema_drift",
    "frontmatter_parse",
    "id_mismatch",
    "schema_shape_mismatch",
]

# A kind's file shape (D7 / shape-and-convert): a ``leaf`` is a flat file whose
# basename carries the node id/slug; a ``container`` is a per-node folder holding
# a ``README.md`` plus any children.
Shape = Literal["leaf", "container"]

# This node's OWN identity placeholders: ``{id}`` or ``{slug}``. ``{parent_path}``
# is the *parent's* path (never this node's identity) and ``{n}`` is an ordinal
# counter, so neither marks a node's own folder.
_OWN_ID_RE = re.compile(r"\{(?:id|slug)(?:[:!][^}]*)?\}")


def infer_shape(file_pattern: str) -> Shape:
    """Infer a kind's shape from its ``file_pattern`` (D-1).

    A node is a ``container`` iff it **owns its own folder** — i.e. one of its own
    identity placeholders (``{id}`` or ``{slug}``) appears in a *directory* segment
    of the pattern (``Projects/{id}-{slug}/README.md``, ``People/{id}-{slug}/README.md``).
    Otherwise it is a ``leaf`` — a flat file, whether its id/slug lives in the
    basename (``Notes/{slug}.md``, ``…/decisions/{n:04}-{slug}.md``) or it is a
    parent-nested singleton with no own placeholder at all (``{parent_path}/timeline.md``,
    ``Profile/me.md``). ``{parent_path}`` never makes a container: it is the
    parent's path, not this node's identity.
    """
    directory_segments = file_pattern.split("/")[:-1]
    owns_folder = any(_OWN_ID_RE.search(seg) for seg in directory_segments)
    return "container" if owns_folder else "leaf"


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
    # Read-side name aliases (frontmatter field aliases): alternative frontmatter
    # keys that stand in for ``name`` when *reading* an entity. A parse-side
    # compatibility bridge for vaults authored with a foreign vocabulary (e.g.
    # ``name:`` for a label). Empty ``()`` means canonical-key-only. Round-trips
    # through the ontology YAML exactly like ``enum``; no write-path effect.
    aliases: tuple[str, ...] = ()


def field_value(frontmatter: dict[str, Any], fieldspec: FieldSpec) -> Any:
    """Value at ``fieldspec``'s canonical key, else the first present alias, else ``None``.

    Aliases are tried in declared order (frontmatter field aliases, design D-3); the
    canonical key always wins over any alias. Read-side only — the write path stores
    the canonical key.
    """
    for key in (fieldspec.name, *fieldspec.aliases):
        if key in frontmatter:
            return frontmatter[key]
    return None


def field_present(frontmatter: dict[str, Any], fieldspec: FieldSpec) -> bool:
    """True iff the canonical key OR any declared alias key exists in ``frontmatter``.

    Key-existence based (design D-3): a key present with a ``null`` value still counts
    as present, preserving today's required-field semantics for canonical-null fields.
    Deliberately NOT ``field_value(...) is not None``.
    """
    return any(key in frontmatter for key in (fieldspec.name, *fieldspec.aliases))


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
    # Declared file shape (shape-and-convert, D-1). ``None`` means "infer from
    # ``file_pattern``" — legacy ontologies predating this property still load.
    shape: Shape | None = None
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

    def effective_shape(self) -> Shape:
        """The kind's shape: the declared ``shape`` if set, else inferred from
        ``file_pattern`` (D-1). ``convert`` and the shape-consistency check both
        read shape through this accessor so declaration and inference never diverge.
        """
        return self.shape if self.shape is not None else infer_shape(self.file_pattern)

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


def label_field(schema: KindSchema) -> FieldSpec | None:
    """The kind's human-label ``FieldSpec``: ``title`` if declared, else ``display_name``, else ``None``.

    Encodes the same title-else-display_name precedence the bootstrap kinds use when
    declaring their label alias (design D-5), so declaration and read-side resolution
    agree without hardcoding ``"title"`` at the call sites.
    """
    by_name = {f.name: f for f in schema.fields}
    return by_name.get("title") or by_name.get("display_name")


def valid_parents(child_kind: str, schemas: Iterable[KindSchema]) -> list[str]:
    """Kinds whose composition includes ``child_kind`` (design D-2).

    A child's parents are derived from composition, never declared child-side,
    so ``adr``'s parents (``project``, ``research``) come from those kinds
    listing ``adr`` in their relations. Returns kind names sorted for stability.
    """
    return sorted(s.name for s in schemas if child_kind in s.composition())
