"""Job runner — trust-gated subprocess execution (ADR 0018, revised).

``run_job`` checks trust *before* spawning (untrusted → refused, no exec), then
runs the job as a subprocess under a2kay's own interpreter
(`sys.executable -m a2kay.jobsdk <job>`) through :func:`any_proc.run.call`, which pipes
the arguments, applies the OS limits, enforces the job's ``timeout_seconds`` and parses
the marked JSON result line. The outcome of every run is
appended to a durable :class:`RunHistoryStore` (job-scheduler), so ``job_status``
survives a serve restart; ``execute_job_subprocess`` itself stays a pure
exec-and-parse kernel and the *orchestrator* (``run_job`` here, the scheduler in
serve) owns recording.
"""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import TYPE_CHECKING

from any_proc.run import ArgsError, Limits, call

from a2kay.core.typed_errors import JobInvalidError, TrustRequiredError
from a2kay.services.jobs.history import RunHistoryStore
from a2kay.services.jobs.manifest import JobRecord, discover_all, missing_kinds
from a2kay.services.jobs.protocol import MAX_MODEL_CALLS_ENV
from a2kay.services.jobs.trust import TrustStore

if TYPE_CHECKING:
    from collections.abc import Collection

    from a2kay.core.layout import VaultLayout

# a2kay-level default OS resource limits for every job subprocess (D-3). A job may
# tighten/loosen any of these via a ``resource_limits`` meta block.
#  - memory (RLIMIT_AS): generous for docling's baked CPU models. Strongly
#    enforced on Linux (the deploy target), best-effort on macOS (dev host).
#  - file size (RLIMIT_FSIZE): a hostile parser cannot fill the disk.
#  - process count (RLIMIT_NPROC): a parser cannot fork-bomb. Headroom over what the user
#    already runs (a2kay-azii; any_proc.run.Limits explains why a fixed total fails).
_DEFAULT_MEM_BYTES = 2 * 1024 * 1024 * 1024  # 2 GiB
_DEFAULT_FSIZE_BYTES = 512 * 1024 * 1024  # 512 MiB
_DEFAULT_NPROC = 256


@dataclass(frozen=True)
class JobRunResult:
    name: str
    status: str  # "success" | "failed" | "timed-out"
    duration_ms: int
    result: object = None
    error: str | None = None


def _find(layout: VaultLayout, name: str) -> JobRecord:
    for record in discover_all(layout.jobs_dir):
        if record.path.stem == name or (record.meta and record.meta.name == name):
            return record
    msg = f"job not found: {name}"
    raise JobInvalidError(msg, hint="see `a2kay admin list_jobs`", details={"job": name, "check": "job_not_found"})


def resolve_trusted_record(layout: VaultLayout, name: str, *, registered: Collection[str] | None = None) -> JobRecord:
    """Resolve a valid job record by name; a vault's own job needs the vault trusted, a bundled one does not.

    With ``registered`` (the vault's kinds), a job declaring a kind the vault lacks is
    refused before anything spawns (ADR 0037); ``None`` skips that check.

    Shared by ``run_job`` (in-process) and the in-serve ``JobSpawner`` (loopback)
    so both gate on trust *before* spawning and validate the record identically.
    """
    record = _find(layout, name)
    if not record.bundled and not TrustStore(layout.trust_path).is_trusted(layout.vault_root, layout.jobs_dir):
        msg = f"vault not trusted for jobs: {layout.vault_root}"
        raise TrustRequiredError(
            msg,
            hint="review the jobs, then run `a2kay admin trust_vault`",
            details={"vault": str(layout.vault_root)},
        )
    if not record.valid or record.meta is None:
        msg = f"job invalid: {record.reason}"
        raise JobInvalidError(msg, details={"job": name, "check": "job_metadata_invalid"})
    missing = missing_kinds(record.meta, registered) if registered is not None else ()
    if missing:
        msg = f"job_kinds_missing: {record.meta.name} needs {', '.join(missing)}, which this vault does not register"
        raise JobInvalidError(msg, details={"job": record.meta.name, "check": "job_kinds_missing", "missing": list(missing)})
    return record


# A job runs under a process cap (`nproc`), and anything that loads numpy (sqlite-vec does) starts
# an OpenBLAS pool of one thread per core at import; numpy 2's OpenBLAS aborts the job when the cap
# refuses one. A job needs no BLAS pool: one thread each, unless the operator's env says otherwise.
# Importing the job file would write its bytecode into the vault's .a2kay/jobs/, which boot
# recovery commits as the owner's config (a2kay-w9bm): a job run writes no bytecode.
_JOB_ENV = {"OPENBLAS_NUM_THREADS": "1", "OMP_NUM_THREADS": "1", "PYTHONDONTWRITEBYTECODE": "1"}


def _limits(overrides: dict[str, int]) -> Limits:
    """a2kay's default limits, with the job's ``resource_limits`` block over them (D-3)."""
    return Limits(
        memory_bytes=overrides.get("memory_bytes", _DEFAULT_MEM_BYTES),
        file_size_bytes=overrides.get("file_size_bytes", _DEFAULT_FSIZE_BYTES),
        process_headroom=overrides.get("nproc", _DEFAULT_NPROC),
    )


def execute_job_subprocess(record: JobRecord, name: str, env: dict[str, str], *, args: dict[str, object] | None = None) -> JobRunResult:
    """Spawn ``jobsdk`` for ``record`` with ``env``, enforce its timeout, parse the result.

    The single place the subprocess is run + parsed; callers supply the child env
    (``run_job`` adds nothing, the spawner adds the spoke coordinates). Optional
    ``args`` are validated (JSON object, size-capped) and piped to the child over
    stdin (D-1); a refusal is ``job_args_invalid``. The subprocess runs under a2kay's
    limits with the job's overrides (D-3). Pure: it returns the outcome and records nothing — the
    orchestrator (``run_job`` / the scheduler) appends it to run history.
    ``record.meta`` is non-None (callers pass a record from
    :func:`resolve_trusted_record`).
    """
    meta = record.meta
    if meta is None:
        # `resolve_trusted_record` guarantees this; a caller that skipped it gets a
        # clear failure rather than an AttributeError three lines down.
        msg = f"job record for {record.path} has no metadata"
        raise ValueError(msg)
    argv = [sys.executable, "-m", "a2kay.jobsdk", str(record.path)]
    timeout = meta.timeout_seconds
    try:
        # `{}` for no arguments: any-proc v0.1.0 leaves the child the parent's stdin when
        # `args` is None, and the child's read of an open terminal waits out the timeout
        # (a2kay-eabf). The job sees `{}` for no arguments either way.
        out = call(
            argv,
            args={} if args is None else args,
            env={**_JOB_ENV, **env},
            timeout=timeout,
            limits=_limits(meta.resource_limits),
        )
    except ArgsError as exc:  # the one translation point: refused before anything spawned (D-1)
        msg = f"job {exc}"
        raise JobInvalidError(msg, details={"job": meta.name, "check": "job_args_invalid"}) from exc

    if out.timed_out:
        return JobRunResult(name=name, status="timed-out", duration_ms=out.duration_ms, error=f"exceeded {timeout}s")
    payload = out.result
    if payload is None:
        return JobRunResult(
            name=name,
            status="failed",
            duration_ms=out.duration_ms,
            error=f"no result emitted (exit {out.returncode}): {out.stderr.strip()[:300]}",
        )
    if payload.get("status") == "success":
        return JobRunResult(name=name, status="success", duration_ms=out.duration_ms, result=payload.get("result"))
    diagnostic = {key: payload[key] for key in ("diagnostic", "traceback", "ask", "notice_error") if key in payload}
    return JobRunResult(name=name, status="failed", duration_ms=out.duration_ms, result=diagnostic or None, error=str(payload.get("error")))


def run_job(
    layout: VaultLayout,
    name: str,
    *,
    args: dict[str, object] | None = None,
    env_overrides: dict[str, str] | None = None,
    history: RunHistoryStore | None = None,
    registered: Collection[str] | None = None,
) -> JobRunResult:
    """Run a trusted job by name, enforcing its timeout. Refuses untrusted vaults.

    Records the outcome to ``history`` if given (the caller's shared single-writer
    handle), else opens its own handle on ``layout.runs_db`` for the standalone
    path. Passing the shared handle avoids a second connection to the same file
    in one process. ``registered`` is the vault's kinds, for the
    missing-kind refusal (ADR 0037).
    """
    record = resolve_trusted_record(layout, name, registered=registered)
    env = _child_env(layout, env_overrides)

    started_at = datetime.now(UTC)
    result = execute_job_subprocess(record, name, env, args=args)
    finished_at = datetime.now(UTC)

    store = history or RunHistoryStore.open(layout.runs_db)
    try:
        store.record(result, started_at=started_at, finished_at=finished_at)
    finally:
        if history is None:
            store.close()
    return result


def _child_env(layout: VaultLayout, env_overrides: dict[str, str] | None) -> dict[str, str]:
    env = dict(os.environ)
    env.pop(MAX_MODEL_CALLS_ENV, None)  # only a run by hand sets it, never the server's environment for every run
    env["A2KAY_INSTANCE"] = layout.instance
    env["A2KAY_VAULT"] = str(layout.vault_root)
    env["A2KAY_CONFIG"] = str(layout.config_root)
    if env_overrides:
        env.update(env_overrides)
    return env


__all__ = [
    "JobRunResult",
    "execute_job_subprocess",
    "resolve_trusted_record",
    "run_job",
]
