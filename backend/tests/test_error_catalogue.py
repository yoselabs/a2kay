"""The error catalogue (error-catalogue D3, D4; self-correcting-errors).

Every typed error a2kay raises is one class with one code; the codes are exactly the
catalogue's, none twice; the consumer subset — what an agent can receive from an entity
verb — is the one the spec names. A class declared without a code cannot be defined.
"""

from __future__ import annotations

import gc

import pytest
from a2effect import codes

from a2kay.core import typed_errors as te
from tests._helpers import as_map

#: The catalogue, as design D4 lists it. The consumer subset first, then operator codes.
CONSUMER = frozenset(
    {
        "not_found",
        "unknown_type",
        "ambiguous_ref",
        "link_target_kind",
        "version_conflict",
        "id_exists",
        "child_type_not_permitted",
        "referenced_required",
        "validation_failed",
        "entity_unreadable",
        "double_escaped_body",
        "id_required",
        "server_owned_key",
        "attachment_too_large",
        "attachment_name_collision",
        "attachment_binary_as_text",
        "secret_file_name",
        "lfs_missing",
        "no_attachment",
        "ambiguous_attachment",
        "invalid_filter",
        "bad_order",
        "cursor_mismatch",
        "cursor_expired",
        "unknown_section",
        "duplicate_value",
        "vault_locked",
        "read_only",
        "invalid_argument",
        "dependency_failed",
        "conflict",
        "unknown_argument",
        "index_building",
        "internal_error",
        # entity-sensitivity: what an agent meets when it names withheld content.
        "private_withheld",
        "restricted",
        "consent_declined",
        "consent_unavailable",
        "consent_limit",
        "reply_too_large",
        "sensitivity_lower",
        "trust_raise",
    }
)
OPERATOR = frozenset(
    {
        "ontology_invalid",
        "job_invalid",
        "job_failed",
        "job_config_invalid",
        "trust_required",
        "no_provider",
        "model_budget_exhausted",
        "llm_failed",
        "conversion_failed",
        "search_asset_missing",
        "git_failed",
        "owner_conflict",
        "index_drift",
        "not_a_vault",
        "vault_format",
        "storage_mode",
    }
)
CATALOGUE = CONSUMER | OPERATOR

#: What may be retried: the same call succeeds unchanged or after a re-read.
RETRYABLE = frozenset({"version_conflict", "llm_failed", "git_failed", "index_building"})


def test_every_code_is_in_the_catalogue_and_none_is_missing() -> None:
    live = codes(te.A2KayError)
    assert set(live) == CATALOGUE


def test_the_consumer_subset_is_the_specs() -> None:
    # D-C2's sixteen, `title_required` named `id_required`, plus the codes main already
    # returned as reasons and the two the boundary needs.
    owners = {
        "not_found",
        "unknown_type",
        "ambiguous_ref",
        "link_target_kind",
        "version_conflict",
        "id_exists",
        "child_type_not_permitted",
        "referenced_required",
        "validation_failed",
        "entity_unreadable",
        "double_escaped_body",
        "id_required",
        "attachment_too_large",
        "no_attachment",
        "ambiguous_attachment",
    }
    added = {
        "invalid_argument",
        "unknown_argument",
        "internal_error",
        "server_owned_key",
        "attachment_name_collision",
        "attachment_binary_as_text",
        "secret_file_name",
        "lfs_missing",
        "invalid_filter",
        "bad_order",
        "cursor_mismatch",
        "cursor_expired",
        "unknown_section",
        "duplicate_value",
        "vault_locked",
        "read_only",
        "private_withheld",
        "restricted",
        "consent_declined",
        "consent_unavailable",
        "consent_limit",
        "reply_too_large",
        "sensitivity_lower",
        "trust_raise",
        "dependency_failed",
        "conflict",
        "index_building",
    }
    assert owners | added == CONSUMER


def test_only_the_retryable_codes_are_retryable() -> None:
    live = codes(te.A2KayError)
    assert {code for code, cls in live.items() if cls.retryable} == RETRYABLE


def test_a_typed_error_without_a_code_cannot_be_defined() -> None:
    with pytest.raises(TypeError, match=r"NoCodeError.*code"):

        class NoCodeError(te.A2KayError):
            kind = "input"

    # A refused class remains in __subclasses__ until collection; do not poison later catalogue reads.
    gc.collect()


def test_the_root_cannot_be_raised() -> None:
    with pytest.raises(TypeError, match="abstract"):
        te.A2KayError("x")


def test_no_error_carries_a_reason_on_the_wire() -> None:
    env = te.IdExistsError("id_exists: person/robin-vale", details={"ref": "person/robin-vale"}).to_envelope_dict()
    assert env["code"] == "id_exists"
    assert "reason" not in as_map(env["details"])
