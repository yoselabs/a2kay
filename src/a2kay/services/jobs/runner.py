"""Job runner — trust-gated subprocess execution (ADR 0018, revised).

``run_job`` checks trust *before* spawning (untrusted → refused, no exec), then
runs the job as a subprocess under a2kay's own interpreter
(`sys.executable -m a2kay.jobsdk <job>`), enforces the job's ``timeout_seconds``,
and parses the marker-prefixed JSON result line. The outcome of every run is
appended to a durable :class:`RunHistoryStore` (job-scheduler), so ``job_status``
survives a serve restart; ``execute_job_subprocess`` itself stays a pure
exec-and-parse kernel and the *orchestrator* (``run_job`` here, the scheduler in
serve) owns recording.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

from a2kay.core.typed_errors import JobError, TrustRequiredError
from a2kay.jobsdk import RESULT_MARKER
from a2kay.services.jobs.history import RunHistoryStore
from a2kay.services.jobs.manifest import JobRecord, discover
from a2kay.services.jobs.trust import TrustStore

if TYPE_CHECKING:
    from a2kay.core.layout import VaultLayout


@dataclass(frozen=True)
class JobRunResult:
    name: str
    status: str  # "success" | "failed" | "timed-out"
    duration_ms: int
    result: Any = None
    error: str | None = None


def _find(layout: VaultLayout, name: str) -> JobRecord:
    for record in discover(layout.jobs_dir):
        if record.path.stem == name or (record.meta and record.meta.name == name):
            return record
    raise JobError(f"job not found: {name}", retryable=False, hint="see `a2kay admin list_jobs`")


def resolve_trusted_record(layout: VaultLayout, name: str) -> JobRecord:
    """Refuse untrusted vaults, then resolve a valid job record by name.

    Shared by ``run_job`` (in-process) and the in-serve ``JobSpawner`` (loopback)
    so both gate on trust *before* spawning and validate the record identically.
    """
    trust = TrustStore(layout.trust_path)
    if not trust.is_trusted(layout.vault_root, layout.jobs_dir):
        raise TrustRequiredError(
            f"vault not trusted for jobs: {layout.vault_root}",
            retryable=False,
            hint="review the jobs, then run `a2kay admin trust_vault`",
        )
    record = _find(layout, name)
    if not record.valid or record.meta is None:
        raise JobError(f"job invalid: {record.reason}", retryable=False)
    return record


def execute_job_subprocess(record: JobRecord, name: str, env: dict[str, str]) -> JobRunResult:
    """Spawn ``jobsdk`` for ``record`` with ``env``, enforce its timeout, parse the result.

    The single place the subprocess is run + parsed; callers supply the child env
    (``run_job`` adds nothing, the spawner adds the spoke coordinates). Pure: it
    returns the outcome and records nothing — the orchestrator (``run_job`` / the
    scheduler) appends it to run history. ``record.meta`` is non-None (callers
    pass a record from :func:`resolve_trusted_record`).
    """
    assert record.meta is not None  # guaranteed by resolve_trusted_record
    argv = [sys.executable, "-m", "a2kay.jobsdk", str(record.path)]
    timeout = record.meta.timeout_seconds

    started = time.monotonic()
    try:
        proc = subprocess.run(argv, check=False, capture_output=True, text=True, env=env, timeout=timeout)
    except subprocess.TimeoutExpired:
        duration = int((time.monotonic() - started) * 1000)
        return JobRunResult(name=name, status="timed-out", duration_ms=duration, error=f"exceeded {timeout}s")

    duration = int((time.monotonic() - started) * 1000)
    payload = _parse_result_line(proc.stdout)
    if payload is None:
        return JobRunResult(
            name=name,
            status="failed",
            duration_ms=duration,
            error=f"no result emitted (exit {proc.returncode}): {proc.stderr.strip()[:300]}",
        )
    if payload.get("status") == "success":
        return JobRunResult(name=name, status="success", duration_ms=duration, result=payload.get("result"))
    return JobRunResult(name=name, status="failed", duration_ms=duration, error=str(payload.get("error")))


def run_job(
    layout: VaultLayout,
    name: str,
    *,
    env_overrides: dict[str, str] | None = None,
    history: RunHistoryStore | None = None,
) -> JobRunResult:
    """Run a trusted job by name, enforcing its timeout. Refuses untrusted vaults.

    Records the outcome to ``history`` if given (the caller's shared single-writer
    handle), else opens its own handle on ``layout.runs_db`` for the standalone
    path. Passing the shared handle avoids two read-write DuckDB connections to
    the same file in one process.
    """
    record = resolve_trusted_record(layout, name)
    env = _child_env(layout, env_overrides)

    started_at = datetime.now(UTC)
    result = execute_job_subprocess(record, name, env)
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
    env["A2KAY_INSTANCE"] = layout.instance
    env["A2KAY_VAULT"] = str(layout.vault_root)
    env["A2KAY_CONFIG"] = str(layout.config_root)
    if env_overrides:
        env.update(env_overrides)
    return env


def _parse_result_line(stdout: str) -> dict | None:
    for line in reversed(stdout.splitlines()):
        if line.startswith(RESULT_MARKER):
            try:
                return json.loads(line[len(RESULT_MARKER) :].strip())
            except json.JSONDecodeError:
                return None
    return None


__all__ = [
    "JobRunResult",
    "execute_job_subprocess",
    "resolve_trusted_record",
    "run_job",
]
