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
import os
import sys
import traceback
from pathlib import Path
from typing import TYPE_CHECKING, NotRequired, TypedDict, cast

from any_proc.run import emit, read_args

from a2kay.core.typed_errors import A2KayError
from a2kay.jobsdk.ctx import JobContext, JobCtx, LoopbackCtx
from a2kay.jobsdk.parent_watch import die_with_parent
from a2kay.services.jobs.failure_asks import ensure_failure_ask, failure_asks, failure_run, resolve_failure_asks
from a2kay.services.jobs.protocol import MAX_MODEL_CALLS_ENV, SPOKE_TOKEN_ENV, SPOKE_URL_ENV
from a2kay.services.llm.budget import BudgetedLLM

if TYPE_CHECKING:
    from collections.abc import Callable
    from types import ModuleType

    from pydantic import BaseModel

    from a2kay.core.vault.layout import VaultLayout
    from a2kay.services.jobs.spoke_client import SpokeClient
    from a2kay.services.llm import LLMAdapter
    from a2kay.wire.models import EntityRead


class _JobMeta(TypedDict):
    """The slice of a job's ``__a2kay_job__`` this entry point reads; the manifest holds the rest."""

    name: str
    needs: NotRequired[list[str]]
    llm_provider: NotRequired[str]


def _load_job_module(path: Path) -> ModuleType:
    spec = importlib.util.spec_from_file_location(f"a2kay_job_{path.stem}", path)
    if spec is None or spec.loader is None:  # pragma: no cover - defensive
        msg = f"cannot load job module: {path}"
        raise ImportError(msg)
    module = importlib.util.module_from_spec(spec)
    # Registered while it executes: a @dataclass in the job reads sys.modules[cls.__module__].__dict__
    # (Python 3.14 no longer tolerates a missing entry). The job process ends after one run, so
    # nothing needs removing, and a failed load must not leave a half-built module behind.
    sys.modules[spec.name] = module
    try:
        spec.loader.exec_module(module)
    except BaseException:
        del sys.modules[spec.name]
        raise
    return module


_POSITIONAL_KINDS = (inspect.Parameter.POSITIONAL_ONLY, inspect.Parameter.POSITIONAL_OR_KEYWORD)


def _payload_code(ask: EntityRead) -> object:
    """The ``code`` a failure ask's payload carries, or ``None`` when it has no payload."""
    payload = ask.fields.get("payload")
    return payload.get("code") if isinstance(payload, dict) else None


def _accepts_args(run_fn: Callable[..., object]) -> bool:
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


def _resolve_llm(layout: VaultLayout, meta: _JobMeta, job: str) -> LLMAdapter | None:
    """Resolve the LLM adapter locally when the job declared ``needs: ['llm']``; its ``llm_provider`` pins the provider
    (the job's own choice, e.g. ``codex-cli``), else the registry's decides."""
    if "llm" not in (meta.get("needs") or []):
        return None
    pinned = meta.get("llm_provider")
    provider = pinned if isinstance(pinned, str) and pinned.strip() else None
    from a2kay.services.llm import select_provider  # noqa: PLC0415
    from a2kay.services.llm.budget import BudgetedLLM, ModelAttempts, daily_limit  # noqa: PLC0415

    limit = daily_limit(layout.registry_path, job)
    raw = os.environ.get(MAX_MODEL_CALLS_ENV)
    run_cap = int(raw) if raw else None  # the router validated it; absent means the day's ceiling
    return BudgetedLLM(
        select_provider(layout.registry_path, provider), job=job, limit=limit, attempts=ModelAttempts(layout.runs_db), run_cap=run_cap
    )


#: Builds a job's configuration factory from the layout it runs under (``None`` when it declared none).
type ConfigFor = Callable[[VaultLayout], Callable[[], BaseModel] | None]


def _config_factory(module: ModuleType, meta: _JobMeta, *, job: str, layout: VaultLayout) -> Callable[[], BaseModel] | None:
    """The job's configuration, built on first use, when it declared ``needs: ['config']`` and a module-level ``__a2kay_config__``
    (a pydantic ``BaseSettings`` class); ``None`` otherwise, so ``ctx.config`` refuses."""
    cls = getattr(module, "__a2kay_config__", None)
    if "config" not in (meta.get("needs") or []) or cls is None:
        return None
    from a2kay.jobsdk.config import load_job_config  # noqa: PLC0415

    # A job that shares another's settings (the agent-session importer reads the archive's store) names that job here.
    shared = getattr(module, "__a2kay_config_job__", None)
    return lambda: load_job_config(cls, config_root=layout.config_root, job=str(shared or meta.get("name") or job))


def _build_direct_ctx(
    meta: _JobMeta,
    *,
    job: str,
    instance: str,
    vault_root: Path,
    config_root: Path | None,
    config_for: ConfigFor | None = None,
) -> JobContext:
    """In-process ctx — opens the stores read-write (standalone ``admin run_job``)."""
    from a2kay.app import build_components  # noqa: PLC0415 — lazy: only the in-process path builds the app
    from a2kay.core.vault.layout import VaultLayout  # noqa: PLC0415

    layout = VaultLayout.resolve(instance, vault_root, config_root)
    llm = _resolve_llm(layout, meta, meta.get("name") or job)
    components = build_components(instance, vault_root, config_root)
    return JobContext(
        entity_router=components.entity_router,
        graph_router=components.graph_router,
        search_router=components.search_router,
        meta_router=components.meta_router,
        llm=llm,
        config_factory=config_for(layout) if config_for else None,
        job=job,
    )


def _build_loopback_ctx(
    meta: _JobMeta, *, instance: str, vault_root: Path, config_root: Path | None, config_for: ConfigFor | None = None
) -> tuple[LoopbackCtx, SpokeClient]:
    """Spoke-backed ctx — opens NO stores; funnels writes back through the core.

    Returns ``(ctx, spoke)`` so the caller can close the connection after the run.
    """
    from a2kay.core.vault.layout import VaultLayout  # noqa: PLC0415
    from a2kay.services.jobs.spoke_client import SpokeClient  # noqa: PLC0415

    # ``ctx.llm`` stays local to the subprocess; resolving its provider needs only
    # the registry path from a cheap layout — NOT build_components, so no DB opens.
    layout = VaultLayout.resolve(instance, vault_root, config_root)
    llm = _resolve_llm(layout, meta, meta["name"])
    spoke = SpokeClient(os.environ[SPOKE_URL_ENV], os.environ[SPOKE_TOKEN_ENV])
    return LoopbackCtx(spoke=spoke, llm=llm, config_factory=config_for(layout) if config_for else None), spoke


def run_job_file(job_path: Path, *, instance: str, vault_root: Path, config_root: Path | None) -> dict[str, object]:
    """Run the job's ``run(ctx)`` and return a result payload.

    Dual-mode: with the spoke env vars present (spawned under a live serve) the
    ctx loops back over the internal spoke and no store is opened here; otherwise
    the ctx drives the routers in-process (standalone ``admin run_job``).
    """
    module = _load_job_module(job_path)
    meta = cast("_JobMeta", getattr(module, "__a2kay_job__", {}) or {})  # trusted job metadata is an open object
    run_fn: object = getattr(module, "run", None)  # trusted jobs have arbitrary signatures and results
    if not callable(run_fn):
        return {"status": "failed", "error": "job has no callable run(ctx)"}
    if inspect.iscoroutinefunction(run_fn):
        return {"status": "failed", "error": "async run(ctx) is not supported in v0.1; use a synchronous run"}

    # Read stdin ONCE at startup, before building ctx (D-1). A two-arg job gets
    # the parsed object (or {} when none was sent); a one-arg job is untouched.
    args = read_args()
    wants_args = _accepts_args(run_fn)

    def _invoke_run(ctx: JobCtx) -> object:
        model_job = "llm" in (meta.get("needs") or [])
        prior: list[EntityRead] = failure_asks(ctx, meta["name"]) if model_job else []
        ready = [a for a in prior if _payload_code(a) == "no_provider"]
        resolve_failure_asks(ctx, ready)  # factory readiness is cheap; no model call is needed to verify setup
        with failure_run():  # a question this run raises again is not one it resolves
            result: object = run_fn(ctx, args if args is not None else {}) if wants_args else run_fn(ctx)  # a job returns arbitrary JSON
            if model_job and isinstance(ctx.llm, BudgetedLLM) and ctx.llm.completed:
                resolve_failure_asks(ctx, prior)
        return result

    def config_for(layout: VaultLayout) -> Callable[[], BaseModel] | None:
        return _config_factory(module, meta, job=job_path.stem, layout=layout)

    loopback = SPOKE_URL_ENV in os.environ and SPOKE_TOKEN_ENV in os.environ
    if loopback:
        ctx, spoke = _build_loopback_ctx(meta, instance=instance, vault_root=vault_root, config_root=config_root, config_for=config_for)
        try:
            result = _invoke_run(ctx)
        finally:
            spoke.close()
    else:
        ctx = _build_direct_ctx(
            meta, job=job_path.stem, instance=instance, vault_root=vault_root, config_root=config_root, config_for=config_for
        )
        result = _invoke_run(ctx)
    return {"status": "success", "result": result}


def _failure_ask(job_path: Path, layout: VaultLayout, exc: Exception) -> str:
    """Report setup failures even when building the model context failed."""
    from a2kay.services.jobs.manifest import discover  # noqa: PLC0415

    meta = next(r.meta for r in discover(job_path.parent) if r.path == job_path and r.meta is not None)
    neutral: _JobMeta = {"name": meta.name, "needs": []}  # the same open job metadata, with no model dependency
    if SPOKE_URL_ENV in os.environ and SPOKE_TOKEN_ENV in os.environ:
        ctx, spoke = _build_loopback_ctx(neutral, instance=layout.instance, vault_root=layout.vault_root, config_root=layout.config_root)
        try:
            return ensure_failure_ask(ctx, meta.name, exc)
        finally:
            spoke.close()
    direct = _build_direct_ctx(
        neutral, job=meta.name, instance=layout.instance, vault_root=layout.vault_root, config_root=layout.config_root
    )
    return ensure_failure_ask(direct, meta.name, exc)


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv:
        emit({"status": "failed", "error": "usage: python -m a2kay.jobsdk <job.py>"})
        return 2
    job_path = Path(argv[0])
    if SPOKE_URL_ENV in os.environ and SPOKE_TOKEN_ENV in os.environ:
        _ = die_with_parent(os.getppid())  # a looped-back job ends with the server it calls (a2kay-erqk)
    instance = os.environ.get("A2KAY_INSTANCE", "default")
    vault_root = Path(os.environ["A2KAY_VAULT"]) if "A2KAY_VAULT" in os.environ else Path.cwd()
    config_root = Path(os.environ["A2KAY_CONFIG"]) if os.environ.get("A2KAY_CONFIG") else None

    payload: dict[str, object]  # a job's structured result and typed diagnostic are open JSON objects
    try:
        payload = run_job_file(job_path, instance=instance, vault_root=vault_root, config_root=config_root)
    except Exception as exc:  # noqa: BLE001 — any job failure is reported as a payload, never raised
        payload = {"status": "failed", "error": f"{type(exc).__name__}: {exc}", "traceback": traceback.format_exc()}
        if isinstance(exc, A2KayError):
            payload["diagnostic"] = exc.to_envelope_dict()
        try:
            from a2kay.core.vault.layout import VaultLayout  # noqa: PLC0415

            payload["ask"] = _failure_ask(job_path, VaultLayout.resolve(instance, vault_root, config_root), exc)
        except Exception as notice_exc:  # noqa: BLE001 — retain the original failure even if notice publication fails
            payload["notice_error"] = f"{type(notice_exc).__name__}: {notice_exc}"

    emit(payload)
    return 0 if payload.get("status") == "success" else 1
