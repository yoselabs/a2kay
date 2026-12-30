from __future__ import annotations

import os
import sys
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Protocol

from any_proc import run as process
from any_proc.run import ArgsError, Limits

from a2kay.core.typed_errors import JobInvalidError, TrustRequiredError
from a2kay.services.jobs.history import JobRunResult, RunHistoryStore
from a2kay.services.jobs.manifest import JobRecord, discover_all, missing_kinds
from a2kay.services.jobs.protocol import MAX_MODEL_CALLS_ENV
from a2kay.services.jobs.trust import TrustStore

if TYPE_CHECKING:
    from collections.abc import Collection

    from a2kay.core.vault.layout import VaultLayout

_DEFAULT_MEM_BYTES = 2 * 1024 * 1024 * 1024
_DEFAULT_FSIZE_BYTES = 512 * 1024 * 1024
_DEFAULT_NPROC = 8192


class JobExecutor(Protocol):
    def __call__(self, record: JobRecord, name: str, env: dict[str, str], *, args: dict[str, object] | None = None) -> JobRunResult: ...


def _find(layout: VaultLayout, name: str) -> JobRecord:
    for record in discover_all(layout.jobs_dir):
        if record.path.stem == name or (record.meta and record.meta.name == name):
            return record
    msg = f"job not found: {name}"
    raise JobInvalidError(msg, hint="see `a2kay admin list_jobs`", details={"job": name, "check": "job_not_found"})


def resolve_trusted_record(layout: VaultLayout, name: str, *, registered: Collection[str] | None = None) -> JobRecord:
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


_JOB_ENV = {"OPENBLAS_NUM_THREADS": "1", "OMP_NUM_THREADS": "1", "PYTHONDONTWRITEBYTECODE": "1"}


def _limits(overrides: dict[str, int]) -> Limits:
    return Limits(
        memory_bytes=overrides.get("memory_bytes", _DEFAULT_MEM_BYTES),
        file_size_bytes=overrides.get("file_size_bytes", _DEFAULT_FSIZE_BYTES),
        process_headroom=overrides.get("nproc", _DEFAULT_NPROC),
    )


def execute_job_subprocess(record: JobRecord, name: str, env: dict[str, str], *, args: dict[str, object] | None = None) -> JobRunResult:
    meta = record.meta
    if meta is None:
        msg = f"job record for {record.path} has no metadata"
        raise ValueError(msg)
    argv = [sys.executable, "-m", "a2kay.jobsdk", str(record.path)]
    timeout = meta.timeout_seconds
    try:
        out = process.call(
            argv,
            args={} if args is None else args,
            env={**_JOB_ENV, **env},
            timeout=timeout,
            limits=_limits(meta.resource_limits),
        )
    except ArgsError as exc:
        msg = f"job {exc}"
        raise JobInvalidError(msg, details={"job": meta.name, "check": "job_args_invalid"}) from exc
    finally:
        failure = sys.exception()
        if failure is not None:
            failure.__dict__["a2kay_job"] = name

    if out.timed_out:
        return JobRunResult(
            name=name,
            status="timed-out",
            duration_ms=out.duration_ms,
            error=f"exceeded {timeout}s",
            result={"stderr": out.stderr} if out.stderr else None,
        )
    payload = out.result
    if payload is None:
        return JobRunResult(
            name=name,
            status="failed",
            duration_ms=out.duration_ms,
            error=f"no result emitted (exit {out.returncode}): {out.stderr.strip()}",
        )
    diagnostic = {key: payload[key] for key in ("diagnostic", "traceback", "ask", "notice_error", "network_outage") if key in payload}
    if out.stderr:
        diagnostic["stderr"] = out.stderr
    if payload.get("status") == "success":
        result = payload.get("result")
        if diagnostic:
            result = {**(result if isinstance(result, dict) else {"result": result}), **diagnostic}
        return JobRunResult(name=name, status="success", duration_ms=out.duration_ms, result=result)
    return JobRunResult(name=name, status="failed", duration_ms=out.duration_ms, result=diagnostic or None, error=str(payload.get("error")))


def run_job(
    layout: VaultLayout,
    name: str,
    *,
    args: dict[str, object] | None = None,
    env_overrides: dict[str, str] | None = None,
    history: RunHistoryStore | None = None,
    registered: Collection[str] | None = None,
    execute: JobExecutor = execute_job_subprocess,
) -> JobRunResult:
    record = resolve_trusted_record(layout, name, registered=registered)
    env = _child_env(layout, env_overrides)

    started_at = datetime.now(UTC)
    result = execute(record, name, env, args=args)
    finished_at = datetime.now(UTC)

    store = history or RunHistoryStore.open(layout.runs_db)
    try:
        store.record(result, started_at=started_at, finished_at=finished_at, full_run=not (args and args.get("node_uris")))
    finally:
        if history is None:
            store.close()
    return result


def _child_env(layout: VaultLayout, env_overrides: dict[str, str] | None) -> dict[str, str]:
    env = dict(os.environ)
    env.pop(MAX_MODEL_CALLS_ENV, None)
    env["A2KAY_INSTANCE"] = layout.instance
    env["A2KAY_VAULT"] = str(layout.vault_root)
    env["A2KAY_CONFIG"] = str(layout.config_root)
    if env_overrides:
        env.update(env_overrides)
    return env


__all__ = [
    "execute_job_subprocess",
    "resolve_trusted_record",
    "run_job",
]
