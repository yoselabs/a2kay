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
