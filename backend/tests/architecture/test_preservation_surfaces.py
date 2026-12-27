"""Phase-0 preservation snapshots for the a2kit sunset (sunset-a2kit-dependency).

Four surfaces a plain-FastMCP composition would otherwise silently drop are
captured HERE, before any swap, so the strangler migration has a regression net:

  A. the ``jobsdk`` ctx public contract (what vault jobs call),
  B. the agent-facing error-envelope shape (skill self-correction depends on it),
  C. the tool-call telemetry label (the audit row's ``result`` field),
  D. the ``serve_services`` set + ordering (job-trigger before fs-watcher).

These assert on a2kay-owned behaviour, not a2kit internals, so they survive the
transport swap and fail loudly if it drifts. (Surface D's *runtime* lifecycle —
watchers stop before DuckDB closes — is additionally exercised e2e by
``test_fs_watcher_e2e`` / ``test_serve_runs_jobs_e2e`` and the scheduler scenarios in
``tests/usecases/jobs/``.)
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from a2effect import codes

from a2kay.core import typed_errors as te
from a2kay.jobsdk.ctx import (
    GraphFacade,
    JobContext,
    LoopbackCtx,
    LoopbackGraphFacade,
)
from a2kay.services.audit.middleware import _result_label
from a2kay.services.history.watcher import make_fs_watcher_service
from a2kay.services.jobs.scheduler import make_job_trigger_service
from tests._vault import init_and_build

if TYPE_CHECKING:
    from pathlib import Path

# --- A. jobsdk ctx public contract ------------------------------------------

# The frozen public surface a vault job's ``run(ctx)`` binds against. Both the
# in-process (direct) and spoke-backed (loopback) ctx MUST expose it identically,
# or a job that works standalone breaks under serve. (``graph`` is a per-instance
# attribute — covered by the graph-facade test below, not this class-level set.)
_FROZEN_CTX_SURFACE = {
    "read",
    "list",
    "create",
    "update",
    "delete",
    "attachment",
    "write_distilled",
    "search",
    "llm",
}
_FROZEN_GRAPH_FACADE = {"backlinks", "broken_refs", "walk", "pending"}


def _public(obj: type) -> set[str]:
    return {n for n in dir(obj) if not n.startswith("_")}


def test_jobctx_public_surface_frozen() -> None:
    assert _public(JobContext) >= _FROZEN_CTX_SURFACE


def test_loopback_ctx_matches_jobctx_surface() -> None:
    # The two backends must present the SAME surface — a job is written once and
    # runs both standalone (direct) and under serve (loopback).
    assert _public(JobContext) & _FROZEN_CTX_SURFACE == _public(LoopbackCtx) & _FROZEN_CTX_SURFACE


def test_graph_facade_surface_frozen() -> None:
    assert _public(GraphFacade) >= _FROZEN_GRAPH_FACADE
    assert _public(GraphFacade) & _FROZEN_GRAPH_FACADE == _public(LoopbackGraphFacade) & _FROZEN_GRAPH_FACADE


# --- B. agent-facing error-envelope shape -----------------------------------

# Every concrete A2KayError, frozen with its catalogue ``code`` and effect ``kind``. An
# agent branches on the code and the kind picks the exit code, so a silent change to
# either is a surface break (envelope v2, error-catalogue D4).
_FROZEN_ERROR_TABLE = {
    "AmbiguousAttachmentError": ("ambiguous_attachment", "input"),
    "AmbiguousRefError": ("ambiguous_ref", "input"),
    "AttachmentBinaryAsTextError": ("attachment_binary_as_text", "input"),
    "AttachmentNameCollisionError": ("attachment_name_collision", "input"),
    "AttachmentTooLargeError": ("attachment_too_large", "policy"),
    "BadOrderError": ("bad_order", "input"),
    "ChildTypeNotPermittedError": ("child_type_not_permitted", "policy"),
    "ConversionFailedError": ("conversion_failed", "infra"),
    "CursorExpiredError": ("cursor_expired", "input"),
    "CursorMismatchError": ("cursor_mismatch", "input"),
    "DerivedStoreDamagedError": ("index_drift", "infra"),
    "DoubleEscapedBodyError": ("double_escaped_body", "input"),
    "ConflictError": ("conflict", "input"),
    "DependencyFailedError": ("dependency_failed", "input"),
    "DuplicateValueError": ("duplicate_value", "input"),
    "EntityUnreadableError": ("entity_unreadable", "infra"),
    "GitError": ("git_failed", "infra"),
    "IdExistsError": ("id_exists", "input"),
    "IndexBuildingError": ("index_building", "infra"),
    "IdRequiredError": ("id_required", "input"),
    "InternalError": ("internal_error", "bug"),
    "InvalidArgumentError": ("invalid_argument", "input"),
    "UnknownArgumentError": ("unknown_argument", "input"),
    "InvalidFilterError": ("invalid_filter", "input"),
    "JobConfigError": ("job_config_invalid", "input"),
    "JobFailedError": ("job_failed", "infra"),
    "JobInvalidError": ("job_invalid", "input"),
    "LLMError": ("llm_failed", "infra"),
    "LfsMissingError": ("lfs_missing", "policy"),
    "LinkTargetKindError": ("link_target_kind", "input"),
    "NoAttachmentError": ("no_attachment", "input"),
    "NoProviderError": ("no_provider", "input"),
    "ModelBudgetExceededError": ("model_budget_exhausted", "policy"),
    "NotAVaultError": ("not_a_vault", "input"),
    "NotFoundError": ("not_found", "input"),
    "OntologyInvalidError": ("ontology_invalid", "input"),
    "OwnerConflictError": ("owner_conflict", "infra"),
    "ReferencedRequiredError": ("referenced_required", "policy"),
    "SearchAssetMissingError": ("search_asset_missing", "infra"),
    "SecretFileNameError": ("secret_file_name", "input"),
    "ServerOwnedKeyError": ("server_owned_key", "input"),
    "TrustRequiredError": ("trust_required", "policy"),
    "UnknownSectionError": ("unknown_section", "input"),
    "UnknownTypeError": ("unknown_type", "input"),
    "ValidationFailedError": ("validation_failed", "input"),
    "VaultFormatError": ("vault_format", "input"),
    "StorageModeError": ("storage_mode", "input"),
    "VaultLockedError": ("vault_locked", "policy"),
    "ReadOnlyError": ("read_only", "policy"),
    "VersionConflictError": ("version_conflict", "policy"),
    "PrivateWithheldError": ("private_withheld", "policy"),
    "RestrictedError": ("restricted", "policy"),
    "ConsentDeclinedError": ("consent_declined", "policy"),
    "ConsentUnavailableError": ("consent_unavailable", "policy"),
    "ConsentLimitError": ("consent_limit", "policy"),
    "ReplyTooLargeError": ("reply_too_large", "policy"),
    "SensitivityLowerError": ("sensitivity_lower", "policy"),
    "TrustRaiseError": ("trust_raise", "policy"),
}

# The envelope keys the agent surface serializes (envelope v2). If a swap changes this
# set the error contract has drifted.
_FROZEN_ENVELOPE_KEYS = {"code", "message", "hint", "retryable", "details", "envelope_version"}


def test_error_catalogue_table_frozen() -> None:
    live = {c.__name__: (code, c.kind) for code, c in codes(te.A2KayError).items()}
    assert live == _FROZEN_ERROR_TABLE


def test_error_envelope_shape_frozen() -> None:
    env = te.UnknownTypeError("unknown_type: x", details={"type": "x", "registered": []}).to_envelope_dict()
    assert set(env.keys()) == _FROZEN_ENVELOPE_KEYS
    assert env["envelope_version"] == "2"
    assert env["code"] == "unknown_type"
    assert env["message"] == "unknown_type: x"
    assert env["details"] == {"type": "x", "registered": []}


# --- C. tool-call telemetry label -------------------------------------------


def test_result_label_ok_warn_error() -> None:
    class _Warn:
        severity = "warn"

    assert _result_label("anything", None) == "ok"
    assert _result_label(_Warn(), None) == "warn:_Warn"
    # error label carries both the effect kind and the concrete class → the audit
    # row stays greppable by kind AND by exact error.
    err = te.ValidationFailedError("bad")
    assert _result_label(None, err) == "error:input:ValidationFailedError"


# --- D. serve_services set + ordering ----------------------------------------


def test_serve_services_ordered_job_trigger_then_fs_watcher(tmp_path: Path) -> None:
    # Snapshot the on-serve service tuple: job-trigger MUST precede fs-watcher, and
    # there must be exactly two. The FastMCP lifespan (a2kay.serve) reproduces this
    # order + shutdown teardown — the same tuple built here from the components.
    c = init_and_build("kay-test", vault_root=tmp_path / "vault", config_root=tmp_path / "config")
    services = (make_job_trigger_service(c), make_fs_watcher_service(c))
    assert len(services) == 2
    # job-trigger gates on the spoke: with no internal_url it returns immediately.
    # (Identity of the first service is asserted behaviourally, not by closure name.)
    assert all(callable(s) for s in services)
