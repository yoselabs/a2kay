from __future__ import annotations

from typing import TYPE_CHECKING

from a2kay.core.schema import children_of
from a2kay.core.vault_placement import infer_shape

if TYPE_CHECKING:
    from collections.abc import Iterable

    from a2kay.core.schema import EntityType

from a2kay.services.validation.results import SchemaFinding


def check_composition_targets(schema: EntityType, known_types: frozenset[str]) -> list[str]:
    return [f"composition_unknown_type:{parent}->{schema.name}" for parent in schema.parents if parent not in known_types]


def _is_sole_child(child_type: str, schemas: Iterable[EntityType]) -> bool:
    all_schemas = list(schemas)
    parents = next((s.parents for s in all_schemas if s.name == child_type), ())
    return bool(parents) and all(children_of(parent, all_schemas) == [child_type] for parent in parents)


def check_pattern_shape(schema: EntityType, all_schemas: list[EntityType]) -> list[str]:
    if not schema.parents:
        return []
    marker = "{parent_path}/"
    if marker not in schema.file_pattern:
        return []
    suffix = schema.file_pattern.split(marker, 1)[1]
    if "/" not in suffix and not _is_sole_child(schema.name, all_schemas):
        return ["pattern_cardinality_mismatch:missing_grouping_folder"]
    return []


def check_shape_mismatch(schema: EntityType) -> list[str]:
    inferred = infer_shape(schema.file_pattern)
    if schema.shape == inferred:
        return []
    return [f"schema_shape_mismatch:declared={schema.shape} inferred={inferred}"]


def schema_findings(schemas: dict[str, EntityType]) -> list[SchemaFinding]:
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
