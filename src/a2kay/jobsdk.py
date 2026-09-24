"""Job subprocess entry point — `python -m a2kay.jobsdk <job.py>` (ADR 0018).

Runs inside the trusted subprocess the runner spawns under a2kay's own
interpreter. It builds the app in-process, constructs the job's ``ctx``, calls
the job's ``run(ctx)``, and emits a single marker-prefixed JSON result line on
stdout that the runner parses. The runner has already verified trust before
spawning — loading the job module here executes its top-level code by design.

v0.1 jobs are synchronous: ``ctx`` methods drive the async routers via
``asyncio.run`` per call, so an ``async def run`` would nest event loops. An
async ``run`` is rejected with a clear error.
"""

from __future__ import annotations

import importlib.util
import inspect
import json
import os
import sys
import traceback
from pathlib import Path
from typing import Any

from a2kay.services.jobs.ctx import JobContext, LoopbackCtx

RESULT_MARKER = "__A2KAY_JOB_RESULT__"

# Env vars the in-serve spawner sets to route a job back over the spoke. Their
# presence selects LoopbackCtx (no store open) over the in-process DirectCtx.
_SPOKE_URL_ENV = "A2KAY_SPOKE_URL"
_SPOKE_TOKEN_ENV = "A2KAY_SPOKE_TOKEN"  # noqa: S105 — the env var's NAME, not a secret


def _load_job_module(path: Path) -> Any:
    spec = importlib.util.spec_from_file_location(f"a2kay_job_{path.stem}", path)
    if spec is None or spec.loader is None:  # pragma: no cover - defensive
        msg = f"cannot load job module: {path}"
        raise ImportError(msg)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _emit(payload: dict[str, Any]) -> None:
    """Print the result on its own marker-prefixed line (runner parses this)."""
    print(f"{RESULT_MARKER} {json.dumps(payload)}")  # noqa: T201 — stdout IS the wire here


def _read_args() -> dict[str, Any] | None:
    """Read the child's stdin once and parse it as the job's arguments (D-1).

    Arguments arrive over stdin as a single JSON object; empty/absent stdin means
    no args (``None``). The runner has already validated shape + size before the
    spawn, so a non-object here is a bug and is surfaced as a failure.
    """
    try:
        raw = sys.stdin.read()
    except (OSError, ValueError):
        # No readable stdin (e.g. a closed/detached fd, or an in-process test
        # harness that captured it) → no args.
        return None
    if not raw.strip():
        return None
    parsed = json.loads(raw)
    if not isinstance(parsed, dict):  # pragma: no cover - runner validates upstream
        msg = "job arguments must be a JSON object"
        raise TypeError(msg)
    return parsed


_POSITIONAL_KINDS = (inspect.Parameter.POSITIONAL_ONLY, inspect.Parameter.POSITIONAL_OR_KEYWORD)


def _accepts_args(run_fn: Any) -> bool:
    """True when ``run`` can take a second positional argument (opt-in, D-2).

    ``*args`` counts. Counting only the two named positional kinds meant
    ``def run(ctx, *args)`` reported False and had its arguments silently dropped —
    a job that declared it wanted them, ran, and got none, with no error anywhere.
    AGENTS.md §2: a reader over source accepts every spelling the language allows.
    """
    params = list(inspect.signature(run_fn).parameters.values())
    if any(p.kind is inspect.Parameter.VAR_POSITIONAL for p in params):
        return True
    return len([p for p in params if p.kind in _POSITIONAL_KINDS]) >= 2


def _resolve_llm(registry_path: Path, needs: list[str]) -> Any:
    """Resolve the LLM adapter locally when the job declared ``needs: ['llm']``."""
    if "llm" not in needs:
        return None
    from a2kay.services.llm import select_provider  # noqa: PLC0415

    return select_provider(registry_path)


def _build_direct_ctx(meta: dict[str, Any], *, instance: str, vault_root: Path, config_root: Path | None) -> JobContext:
    """In-process ctx — opens the stores read-write (standalone ``admin run_job``)."""
    from a2kay.app import build_components  # noqa: PLC0415 — lazy: avoids the app→jobs→jobsdk import cycle

    components = build_components(instance, vault_root, config_root)
    llm = _resolve_llm(components.layout.registry_path, meta.get("needs") or [])
    return JobContext(
        entity_router=components.entity_router,
        graph_router=components.graph_router,
        meta_router=components.meta_router,
        llm=llm,
    )


def _build_loopback_ctx(meta: dict[str, Any], *, instance: str, vault_root: Path, config_root: Path | None) -> tuple[Any, Any]:
    """Spoke-backed ctx — opens NO stores; funnels writes back through the core.

    Returns ``(ctx, spoke)`` so the caller can close the connection after the run.
    """
    from a2kay.core.layout import VaultLayout  # noqa: PLC0415
    from a2kay.services.jobs.spoke_client import SpokeClient  # noqa: PLC0415

    # ``ctx.llm`` stays local to the subprocess; resolving its provider needs only
    # the registry path from a cheap layout — NOT build_components, so no DB opens.
    layout = VaultLayout.resolve(instance, vault_root, config_root)
    llm = _resolve_llm(layout.registry_path, meta.get("needs") or [])
    spoke = SpokeClient(os.environ[_SPOKE_URL_ENV], os.environ[_SPOKE_TOKEN_ENV])
    return LoopbackCtx(spoke=spoke, llm=llm), spoke


def run_job_file(job_path: Path, *, instance: str, vault_root: Path, config_root: Path | None) -> dict[str, Any]:
    """Run the job's ``run(ctx)`` and return a result payload.

    Dual-mode: with the spoke env vars present (spawned under a live serve) the
    ctx loops back over the internal spoke and no store is opened here; otherwise
    the ctx drives the routers in-process (standalone ``admin run_job``).
    """
    module = _load_job_module(job_path)
    meta = getattr(module, "__a2kay_job__", {}) or {}
    run_fn = getattr(module, "run", None)
    if not callable(run_fn):
        return {"status": "failed", "error": "job has no callable run(ctx)"}
    if inspect.iscoroutinefunction(run_fn):
        return {"status": "failed", "error": "async run(ctx) is not supported in v0.1; use a synchronous run"}

    # Read stdin ONCE at startup, before building ctx (D-1). A two-arg job gets
    # the parsed object (or {} when none was sent); a one-arg job is untouched.
    args = _read_args()
    wants_args = _accepts_args(run_fn)

    def _invoke_run(ctx: Any) -> Any:
        return run_fn(ctx, args if args is not None else {}) if wants_args else run_fn(ctx)

    loopback = _SPOKE_URL_ENV in os.environ and _SPOKE_TOKEN_ENV in os.environ
    if loopback:
        ctx, spoke = _build_loopback_ctx(meta, instance=instance, vault_root=vault_root, config_root=config_root)
        try:
            result = _invoke_run(ctx)
        finally:
            spoke.close()
    else:
        ctx = _build_direct_ctx(meta, instance=instance, vault_root=vault_root, config_root=config_root)
        result = _invoke_run(ctx)
    return {"status": "success", "result": result}


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv:
        _emit({"status": "failed", "error": "usage: python -m a2kay.jobsdk <job.py>"})
        return 2
    job_path = Path(argv[0])
    instance = os.environ.get("A2KAY_INSTANCE", "default")
    vault_root = Path(os.environ["A2KAY_VAULT"]) if "A2KAY_VAULT" in os.environ else Path.cwd()
    config_root = Path(os.environ["A2KAY_CONFIG"]) if os.environ.get("A2KAY_CONFIG") else None

    try:
        payload = run_job_file(job_path, instance=instance, vault_root=vault_root, config_root=config_root)
    except Exception as exc:  # noqa: BLE001 — any job failure is reported as a payload, never raised
        payload = {"status": "failed", "error": f"{type(exc).__name__}: {exc}", "traceback": traceback.format_exc()}

    _emit(payload)
    return 0 if payload.get("status") == "success" else 1


if __name__ == "__main__":
    raise SystemExit(main())
