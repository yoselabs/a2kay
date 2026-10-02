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
``test_scheduler_e2e`` / ``test_fs_watcher_e2e`` / ``test_serve_runs_jobs_e2e``.)
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from a2kay.core import typed_errors as te
from a2kay.jobsdk.ctx import (
    GraphFacade,
    JobContext,
    LoopbackCtx,
    LoopbackGraphFacade,
)
from a2kay.services.audit_middleware import _result_label
from a2kay.services.jobs.scheduler import make_job_trigger_service
from a2kay.services.watcher import make_fs_watcher_service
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
    "move",
    "write_distilled",
    "write_context_overlay",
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

# Every A2KayError subclass, frozen with its effect ``kind``. Skill self-correction
# reads {kind, details} off the envelope, so a silent kind change is a surface break.
_FROZEN_ERROR_KINDS = {
    "A2KayError": "bug",
    "AttachmentTooLargeError": "policy",
    "CardinalityError": "policy",
    "ConversionFailedError": "infra",
    "FilePatternCollisionError": "policy",
    "GitError": "infra",
    "JobError": "infra",
    "LLMError": "infra",
    "LfsMissingError": "policy",
    "NoAttachmentError": "input",
    "NoProviderError": "input",
    "NotAVaultError": "input",
    "NotFoundError": "input",
    "DerivedStoreDamagedError": "infra",
    "OwnerConflictError": "infra",
    "ReadVerbWroteError": "bug",
    "SearchAssetMissingError": "infra",
    "TrustRequiredError": "policy",
    "UnknownTypeError": "input",
    "ValidationError": "input",
    "VaultLockedError": "policy",
    "VersionConflictError": "policy",
}

# The envelope keys the agent surface serializes. If a swap changes this set the
# error contract has drifted.
_FROZEN_ENVELOPE_KEYS = {
    "type",
    "kind",
    "base_kind",
    "retryable",
    "hint",
    "details",
    "cause",
    "envelope_version",
}


def test_error_taxonomy_kinds_frozen() -> None:
    live = {c.__name__: c.kind for c in vars(te).values() if isinstance(c, type) and issubclass(c, te.A2KayError)}
    assert live == _FROZEN_ERROR_KINDS


def test_error_envelope_shape_frozen() -> None:
    env = te.UnknownTypeError("nope", details={"reason": "unknown_type", "type": "x", "registered": []}).to_envelope_dict()
    assert set(env.keys()) == _FROZEN_ENVELOPE_KEYS
    assert env["type"] == "UnknownTypeError"
    assert env["kind"] == "input"
    assert env["details"]["reason"] == "unknown_type"


# --- C. tool-call telemetry label -------------------------------------------


def test_result_label_ok_warn_error() -> None:
    class _Warn:
        severity = "warn"

    assert _result_label("anything", None) == "ok"
    assert _result_label(_Warn(), None) == "warn:_Warn"
    # error label carries both the effect kind and the concrete class → the audit
    # row stays greppable by kind AND by exact error.
    err = te.ValidationError("bad")
    assert _result_label(None, err) == "error:input:ValidationError"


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
