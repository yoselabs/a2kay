from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from a2kay.core.schema import CheckName, EntityType, Severity
    from a2kay.services.findings import Finding


DEFAULT_SEVERITY: dict[CheckName, Severity] = {
    "required_field": "block",
    "body_policy": "block",
    "type_coerce": "warn",
    "broken_ref": "warn",
    "schema_drift": "warn",
    "frontmatter_parse": "block",
    "id_written_twice": "warn",
    "unplaced_file": "warn",
    "relation_as_field": "block",
    "type_mismatch": "warn",
    "schema_shape_mismatch": "warn",
    "link_format": "block",
    "link_target": "block",
    "not_an_option": "block",
    "duplicate_member": "block",
    "undeclared_field": "block",
    "invalid_status": "block",
    "invalid_value": "block",
    "too_long": "block",
    "missing_section": "block",
    "wrong_type": "block",
    "link_not_found": "block",
    "title_markup": "block",
    "path_link": "block",
    "link_label_mismatch": "block",
    "known_key_in_extra": "block",
    "duplicate_entity": "block",
    "duplicate_body": "warn",
    "duplicate_alias": "block",
    "shadowed_name": "info",
    "invalid_id": "block",
    "plugin_not_installed": "block",
    "field_type_clash": "block",
    "unresolved_deictic": "info",
    "near_duplicate": "warn",
    "source_lost": "info",
    "source_unpicked": "info",
    "excerpt_missing": "info",
    "quote_not_found": "warn",
    "circular_evidence": "warn",
    "stage_not_of_project": "block",
    "outside_stage_range": "info",
    "local_path_outside_vault": "warn",
    "gap_unsupported": "info",
    "gap_stale_evidence": "info",
    "gap_conflict": "info",
    "gap_cites_done": "info",
    "thread_missing": "info",
    "provenance_predates": "info",
    "expired": "warn",
    "waiting_link": "warn",
    "job_kinds_missing": "info",
    "model_budget_exhausted": "warn",
    "unbound_link": "warn",
    "novelty_unchecked": "warn",
    "composition_unknown_type": "warn",
    "pattern_cardinality_mismatch": "warn",
    "ambiguous_name": "block",
    "unmatched_speaker": "warn",
    "project_without_evidence": "info",
}


ALWAYS_BLOCK: frozenset[CheckName] = frozenset({"frontmatter_parse"})


GATE_BLOCK: frozenset[CheckName] = frozenset()


def severity_for(check: CheckName, schema: EntityType | None) -> Severity:
    if check in ALWAYS_BLOCK:
        return "block"
    if schema and check in schema.validation_overrides:
        return schema.validation_overrides[check]
    return DEFAULT_SEVERITY[check]


def is_condition_one_of(finding: Finding) -> bool:
    return finding.check == "required_field" and finding.reason.startswith("missing:one of") and "(required when" in finding.reason


def blocks_at_write(finding: Finding, type_: str) -> bool:
    if finding.check == "excerpt_missing":
        return str((finding.facts or {}).get("record", "")).startswith("conversation/")
    return finding.check == "unresolved_deictic" and type_ == "observation"


def _aggregate_severity(*severities: Severity | None) -> Severity | None:
    if any(s == "block" for s in severities):
        return "block"
    if any(s == "warn" for s in severities):
        return "warn"
    return None
