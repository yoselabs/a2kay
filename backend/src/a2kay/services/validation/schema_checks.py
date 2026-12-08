"""Ontology consistency checks over the registered kinds: composition targets, file pattern shape, declared shape (ADR 0027 D-5/D-6)."""

from __future__ import annotations

from typing import TYPE_CHECKING

from a2kay.core.schema import children_of
from a2kay.core.vault_placement import infer_shape

if TYPE_CHECKING:
    from collections.abc import Iterable

    from a2kay.core.schema import EntityType

from a2kay.services.validation.results import SchemaFinding


def check_composition_targets(schema: EntityType, known_types: frozenset[str]) -> list[str]:
    """Reasons for ``parents`` naming a kind that is not registered."""
    return [f"composition_unknown_type:{parent}->{schema.name}" for parent in schema.parents if parent not in known_types]


def _is_sole_child(child_type: str, schemas: Iterable[EntityType]) -> bool:
    """True when ``child_type`` is the only kind under every parent it names — the parent's
    own folder already groups them (``register`` → ``register_item``), so no extra grouping
    folder is needed. False if any parent also holds another kind (``project`` needs
    ``decisions/``, … apart)."""
    all_schemas = list(schemas)
    parents = next((s.parents for s in all_schemas if s.name == child_type), ())
    return bool(parents) and all(children_of(parent, all_schemas) == [child_type] for parent in parents)


def check_pattern_shape(schema: EntityType, all_schemas: list[EntityType]) -> list[str]:
    """Reasons for a ``file_pattern`` inconsistent with being a child.

    A child MUST have a grouping folder segment under ``{parent_path}``. Types that are not
    a child of anything (top-level) are exempt. Design D-5.

    Exception: a child whose parent is *dedicated* to it (the parent holds no other kind,
    so its folder already groups the children — ``register`` → ``register_item``) may sit
    flat, mirroring how ``decision`` uses ``decisions/`` only because ``project`` mixes many kinds.
    """
    if not schema.parents:
        return []
    marker = "{parent_path}/"
    if marker not in schema.file_pattern:
        return []  # cannot assess (child pattern is expected to be parent-rooted)
    suffix = schema.file_pattern.split(marker, 1)[1]
    if "/" not in suffix and not _is_sole_child(schema.name, all_schemas):
        return ["pattern_cardinality_mismatch:missing_grouping_folder"]
    return []


def check_shape_mismatch(schema: EntityType) -> list[str]:
    """Reasons for a declared ``shape`` disagreeing with its ``file_pattern`` (D-2).

    A declared shape MUST
    equal the shape inferred from the pattern; a disagreement (e.g. ``shape: leaf``
    on a ``…/README.md`` container pattern) is a ``schema_shape_mismatch`` finding
    (warn-class: an authoring error, not a data-safety threat — effective behavior
    still follows the pattern).
    """
    inferred = infer_shape(schema.file_pattern)
    if schema.shape == inferred:
        return []
    return [f"schema_shape_mismatch:declared={schema.shape} inferred={inferred}"]


def schema_findings(schemas: dict[str, EntityType]) -> list[SchemaFinding]:
    """Whole-set ontology consistency findings (composition targets + pattern shape + shape↔pattern)."""
    known = frozenset(schemas)
    all_list = list(schemas.values())
    findings: list[SchemaFinding] = []
    for name, schema in schemas.items():
        for reason in check_composition_targets(schema, known):
            findings.append(SchemaFinding(type_=name, check="composition_unknown_type", reason=reason))  # noqa: PERF401
        for reason in check_pattern_shape(schema, all_list):
            findings.append(SchemaFinding(type_=name, check="pattern_cardinality_mismatch", reason=reason))  # noqa: PERF401
        for reason in check_shape_mismatch(schema):
            findings.append(SchemaFinding(type_=name, check="schema_shape_mismatch", reason=reason))  # noqa: PERF401
    return findings
