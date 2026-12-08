"""ValidationService — single source of validation truth.

Per ADR 0006/0008, every router that writes goes through the same validator
instance. The service exposes:

- ``validate_entity(type_, frontmatter, body)`` — schema-level checks.
- ``validate_refs(entity)`` — link-level checks; requires a ``RefResolver``.
- ``validate_vault(filter?)`` — fan out over the whole vault.

The service holds an in-memory ``dict[str, EntityType]`` and a ``RefResolver``
protocol; the graph index (Group 4) implements the resolver. Routers only see
the methods above — never instantiate validators directly.

The package is the API: one module per kind of check (``field_checks``, ``rule_checks``,
``schema_checks``, ``link_checks``, ``input_checks``), the severity policy, the ratchet baseline,
the result types, and the service that runs them.
"""

from __future__ import annotations

from a2kay.core.entity import Entity
from a2kay.services.findings import Finding
from a2kay.services.validation.baseline import Baseline, GateViolation, load_baseline, write_baseline
from a2kay.services.validation.results import BrokenRef, RefResolver, SchemaFinding, ValidationResult, VaultReport
from a2kay.services.validation.rule_checks import basis_findings, body_expected, body_sections
from a2kay.services.validation.schema_checks import check_composition_targets, check_pattern_shape, check_shape_mismatch, schema_findings
from a2kay.services.validation.service import ValidationService
from a2kay.services.validation.severity import ALWAYS_BLOCK, DEFAULT_SEVERITY, GATE_BLOCK

__all__ = [
    "ALWAYS_BLOCK",
    "DEFAULT_SEVERITY",
    "GATE_BLOCK",
    "Baseline",
    "BrokenRef",
    "Entity",
    "Finding",
    "GateViolation",
    "RefResolver",
    "SchemaFinding",
    "ValidationResult",
    "ValidationService",
    "VaultReport",
    "basis_findings",
    "body_expected",
    "body_sections",
    "check_composition_targets",
    "check_pattern_shape",
    "check_shape_mismatch",
    "load_baseline",
    "schema_findings",
    "write_baseline",
]
