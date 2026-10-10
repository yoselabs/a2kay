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
import resource
import subprocess
import sys
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any

from a2kay.core.typed_errors import JobInvalidError, TrustRequiredError
from a2kay.services.jobs.history import RunHistoryStore
from a2kay.services.jobs.manifest import JobRecord, discover, missing_kinds
from a2kay.services.jobs.protocol import RESULT_MARKER
from a2kay.services.jobs.trust import TrustStore

if TYPE_CHECKING:
    from collections.abc import Collection

    from a2kay.core.layout import VaultLayout

# Args cap: the serialized JSON object handed to a job over stdin (D-1). 64 KiB is
# generous for a conversion request (path/role) yet bounds a hostile payload.
_MAX_ARGS_BYTES = 64 * 1024

# a2kay-level default OS resource limits for every job subprocess (D-3). A job may
# tighten/loosen any of these via a ``resource_limits`` meta block.
#  - memory (RLIMIT_AS): generous for docling's baked CPU models. Strongly
#    enforced on Linux (the deploy target), best-effort on macOS (dev host).
#  - file size (RLIMIT_FSIZE): a hostile parser cannot fill the disk.
#  - process count (RLIMIT_NPROC): a parser cannot fork-bomb. The OS counts every process
#    (macOS) or thread (Linux) of the user, not the job's own, so the cap is the user's
#    count at spawn plus this headroom (a2kay-azii); a fixed 256 failed on any busy machine.
_DEFAULT_MEM_BYTES = 2 * 1024 * 1024 * 1024  # 2 GiB
_DEFAULT_FSIZE_BYTES = 512 * 1024 * 1024  # 512 MiB
_DEFAULT_NPROC = 256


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
    msg = f"job not found: {name}"
    raise JobInvalidError(msg, hint="see `a2kay admin list_jobs`", details={"job": name, "check": "job_not_found"})


def resolve_trusted_record(layout: VaultLayout, name: str, *, registered: Collection[str] | None = None) -> JobRecord:
    """Refuse untrusted vaults, then resolve a valid job record by name.

    With ``registered`` (the vault's kinds), a job declaring a kind the vault lacks is
    refused before anything spawns (ADR 0037); ``None`` skips that check.

    Shared by ``run_job`` (in-process) and the in-serve ``JobSpawner`` (loopback)
    so both gate on trust *before* spawning and validate the record identically.
    """
    trust = TrustStore(layout.trust_path)
    if not trust.is_trusted(layout.vault_root, layout.jobs_dir):
        msg = f"vault not trusted for jobs: {layout.vault_root}"
        raise TrustRequiredError(
            msg,
            hint="review the jobs, then run `a2kay admin trust_vault`",
            details={"vault": str(layout.vault_root)},
        )
    record = _find(layout, name)
    if not record.valid or record.meta is None:
        msg = f"job invalid: {record.reason}"
        raise JobInvalidError(msg, details={"job": name, "check": "job_metadata_invalid"})
    missing = missing_kinds(record.meta, registered) if registered is not None else ()
    if missing:
        msg = f"job_kinds_missing: {record.meta.name} needs {', '.join(missing)}, which this vault does not register"
        raise JobInvalidError(msg, details={"job": record.meta.name, "check": "job_kinds_missing", "missing": list(missing)})
    return record


def _validate_args(job: str, args: dict[str, Any] | None) -> str | None:
    """Validate on-demand ``args`` BEFORE any spawn; return the JSON to pipe in.

    Args MUST be a JSON object whose serialized form fits the size cap (D-1). A
    non-object or oversized payload is refused with a typed error and NO
    subprocess is spawned. ``None`` (no args) → ``None`` (nothing piped).
    """
    if args is None:
        return None
    if not isinstance(args, dict):
        msg = f"job args must be a JSON object, got {type(args).__name__}"
        raise JobInvalidError(msg, details={"job": job, "check": "job_args_invalid"})
    try:
        encoded = json.dumps(args)
    except (TypeError, ValueError) as exc:
        msg = "job args are not JSON-serializable"
        raise JobInvalidError(msg, details={"job": job, "check": "job_args_invalid"}) from exc
    if len(encoded.encode("utf-8")) > _MAX_ARGS_BYTES:
        msg = f"job args exceed the {_MAX_ARGS_BYTES}-byte cap"
        raise JobInvalidError(msg, details={"job": job, "check": "job_args_invalid"})
    return encoded


def _user_task_count() -> int | None:
    """What RLIMIT_NPROC counts for this user right now: threads on Linux, processes on macOS.

    None when it cannot be read; the process cap is then left as inherited.
    """
    uid = os.getuid()
    proc = Path("/proc")
    if proc.is_dir():
        count = 0
        for entry in proc.iterdir():
            if not entry.name.isdigit():
                continue
            try:
                if entry.stat().st_uid == uid:
                    count += sum(1 for _ in (entry / "task").iterdir())
            except OSError:
                continue
        return count
    try:
        # Absolute path: a launchd job's PATH does not reach /bin tools reliably.
        out = subprocess.run(["/bin/ps", "-U", str(uid), "-o", "pid="], capture_output=True, text=True, check=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return None
    return len(out.stdout.split())


def _rlimit_preexec(limits: dict[str, int]) -> Any:
    """Build a ``preexec_fn`` that applies ``setrlimit`` in the forked child (D-3).

    Runs post-fork / pre-exec (POSIX only). ``setrlimit`` is async-signal-safe, so
    this is safe even under a threaded serve. Defaults are merged with the job's
    ``resource_limits`` override; each cap sets both soft and hard to the value.
    """
    mem = limits.get("memory_bytes", _DEFAULT_MEM_BYTES)
    fsize = limits.get("file_size_bytes", _DEFAULT_FSIZE_BYTES)
    running = _user_task_count()
    nproc = None if running is None else running + limits.get("nproc", _DEFAULT_NPROC)

    def _set(res: int, want: int) -> None:
        # Clamp the target into [., current_hard] so we never try to raise the
        # hard cap above the inherited one. Best-effort: some platforms (notably
        # macOS for RLIMIT_AS, which reports its hard cap as INFINITY yet rejects
        # setting a finite one) refuse the call — swallow that rather than abort
        # the whole spawn. Linux (the deploy target) enforces all three.
        try:
            _soft, hard = resource.getrlimit(res)
            target = want if hard == resource.RLIM_INFINITY else min(want, hard)
            resource.setrlimit(res, (target, hard))
        except (ValueError, OSError):
            pass

    def _apply() -> None:  # pragma: no cover - runs in the forked child, not measured here
        _set(resource.RLIMIT_AS, mem)
        _set(resource.RLIMIT_FSIZE, fsize)
        if nproc is not None:
            _set(resource.RLIMIT_NPROC, nproc)

    return _apply


def execute_job_subprocess(record: JobRecord, name: str, env: dict[str, str], *, args: dict[str, Any] | None = None) -> JobRunResult:
    """Spawn ``jobsdk`` for ``record`` with ``env``, enforce its timeout, parse the result.

    The single place the subprocess is run + parsed; callers supply the child env
    (``run_job`` adds nothing, the spawner adds the spoke coordinates). Optional
    ``args`` are validated (JSON object, size-capped) and piped to the child over
    stdin (D-1). The subprocess runs under ``setrlimit`` caps applied by a
    ``preexec_fn`` (D-3). Pure: it returns the outcome and records nothing — the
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
    stdin_json = _validate_args(meta.name, args)  # raises before any spawn on invalid args
    argv = [sys.executable, "-m", "a2kay.jobsdk", str(record.path)]
    timeout = meta.timeout_seconds
    preexec_fn = _rlimit_preexec(meta.resource_limits)

    started = time.monotonic()
    try:
        proc = subprocess.run(
            argv,
            check=False,
            capture_output=True,
            text=True,
            env=env,
            timeout=timeout,
            input=stdin_json,
            preexec_fn=preexec_fn,
        )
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
    args: dict[str, Any] | None = None,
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
    env["A2KAY_INSTANCE"] = layout.instance
    env["A2KAY_VAULT"] = str(layout.vault_root)
    env["A2KAY_CONFIG"] = str(layout.config_root)
    if env_overrides:
        env.update(env_overrides)
    return env


def _parse_result_line(stdout: str) -> dict[str, Any] | None:
    for line in reversed(stdout.splitlines()):
        if line.startswith(RESULT_MARKER):
            try:
                parsed = json.loads(line[len(RESULT_MARKER) :].strip())
                return parsed if isinstance(parsed, dict) else None
            except json.JSONDecodeError:
                return None
    return None


__all__ = [
    "JobRunResult",
    "execute_job_subprocess",
    "resolve_trusted_record",
    "run_job",
]
