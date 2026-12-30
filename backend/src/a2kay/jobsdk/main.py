from __future__ import annotations

import contextlib
import importlib.util
import inspect
import os
import sys
import traceback
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, NotRequired, TypedDict, cast

from any_proc.run import emit, read_args

from a2kay.core.typed_errors import A2KayError
from a2kay.core.vault.layout import VaultLayout
from a2kay.core.vault.merge_switch import record_merge_on
from a2kay.jobsdk.ctx import JobContext, JobCtx, LoopbackCtx
from a2kay.jobsdk.parent_watch import die_with_parent
from a2kay.services.jobs.claimed_run import calls_agent
from a2kay.services.jobs.failure_asks import ensure_failure_ask, failure_asks, failure_run, resolve_failure_asks
from a2kay.services.jobs.history import RunHistoryStore
from a2kay.services.jobs.manifest import JobMeta, discover
from a2kay.services.jobs.outages import NETWORK_GRACE, network_failure
from a2kay.services.jobs.protocol import MAX_MODEL_CALLS_ENV, SPOKE_TOKEN_ENV, SPOKE_URL_ENV
from a2kay.services.llm.budget import BudgetedLLM

if TYPE_CHECKING:
    from collections.abc import Callable
    from types import ModuleType

    from pydantic import BaseModel

    from a2kay.services.jobs.spoke_client import SpokeClient
    from a2kay.wire.models import EntityRead


class _JobMeta(TypedDict):
    """The slice of a job's ``__a2kay_job__`` this entry point reads; the manifest holds the rest."""

    name: str
    needs: NotRequired[list[str]]
    llm_provider: NotRequired[str]


def _load_job_module(path: Path) -> ModuleType:
    spec = importlib.util.spec_from_file_location(f"a2kay_job_{path.stem}", path)
    if spec is None or spec.loader is None:  # pragma: no cover
        msg = f"cannot load job module: {path}"
        raise ImportError(msg)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    try:
        spec.loader.exec_module(module)
    except BaseException:
        del sys.modules[spec.name]
        raise
    return module


_POSITIONAL_KINDS = (inspect.Parameter.POSITIONAL_ONLY, inspect.Parameter.POSITIONAL_OR_KEYWORD)


def _payload_code(ask: EntityRead) -> object:
    payload = ask.fields.get("payload")
    return payload.get("code") if isinstance(payload, dict) else None


def _accepts_args(run_fn: Callable[..., object]) -> bool:
    params = list(inspect.signature(run_fn).parameters.values())
    if any(p.kind is inspect.Parameter.VAR_POSITIONAL for p in params):
        return True
    return len([p for p in params if p.kind in _POSITIONAL_KINDS]) >= 2


def _resolve_llm(layout: VaultLayout, meta: _JobMeta, job: str) -> BudgetedLLM | None:
    if "llm" not in (meta.get("needs") or []):
        return None
    pinned = meta.get("llm_provider")
    provider = pinned if isinstance(pinned, str) and pinned.strip() else None
    from a2kay.services.llm import select_provider  # noqa: PLC0415
    from a2kay.services.llm.budget import BudgetedLLM, ModelAttempts, daily_limit  # noqa: PLC0415

    limit = daily_limit(layout.registry_path, job)
    raw = os.environ.get(MAX_MODEL_CALLS_ENV)
    run_cap = int(raw) if raw else None
    return BudgetedLLM(
        select_provider(layout.registry_path, provider), job=job, limit=limit, attempts=ModelAttempts(layout.runs_db), run_cap=run_cap
    )


type ConfigFor = Callable[[VaultLayout], Callable[[], BaseModel] | None]


def _config_factory(module: ModuleType, meta: _JobMeta, *, job: str, layout: VaultLayout) -> Callable[[], BaseModel] | None:
    cls = getattr(module, "__a2kay_config__", None)
    if "config" not in (meta.get("needs") or []) or cls is None:
        return None
    from a2kay.jobsdk.config import load_job_config  # noqa: PLC0415

    shared = getattr(module, "__a2kay_config_job__", None)
    return lambda: load_job_config(cls, config_root=layout.config_root, job=str(shared or meta.get("name") or job))


def _build_direct_ctx(
    meta: _JobMeta,
    *,
    job: str,
    instance: str,
    vault_root: Path,
    config_root: Path | None,
    resources: contextlib.ExitStack,
    config_for: ConfigFor | None = None,
    job_paid: bool | None = None,
) -> JobContext:
    from a2kay.app import build_components  # noqa: PLC0415

    layout = VaultLayout.resolve(instance, vault_root, config_root)
    job = meta.get("name") or job
    llm = _resolve_llm(layout, meta, job)
    components = resources.enter_context(contextlib.closing(build_components(instance, vault_root, config_root)))
    if not record_merge_on():
        job_paid = None
    elif job_paid is None:
        job_paid = calls_agent(JobMeta.model_validate(meta), layout.registry_path)
    return JobContext(
        entity_router=components.entity_router,
        graph_router=components.graph_router,
        search_router=components.search_router,
        meta_router=components.meta_router,
        llm=llm,
        config_factory=config_for(layout) if config_for else None,
        job=job,
        job_paid=job_paid,
    )


def _build_loopback_ctx(
    meta: _JobMeta, *, instance: str, vault_root: Path, config_root: Path | None, config_for: ConfigFor | None = None
) -> tuple[LoopbackCtx, SpokeClient]:
    from a2kay.services.jobs.spoke_client import SpokeClient  # noqa: PLC0415

    layout = VaultLayout.resolve(instance, vault_root, config_root)
    llm = _resolve_llm(layout, meta, meta["name"])
    spoke = SpokeClient(os.environ[SPOKE_URL_ENV], os.environ[SPOKE_TOKEN_ENV])
    return LoopbackCtx(spoke=spoke, llm=llm, config_factory=config_for(layout) if config_for else None), spoke


def run_job_file(job_path: Path, *, instance: str, vault_root: Path, config_root: Path | None) -> dict[str, object]:
    module = _load_job_module(job_path)
    meta = cast("_JobMeta", getattr(module, "__a2kay_job__", {}) or {})
    meta["name"] = meta.get("name") or job_path.stem
    run_fn: object = getattr(module, "run", None)
    if not callable(run_fn):
        return {"status": "failed", "error": "job has no callable run(ctx)"}
    if inspect.iscoroutinefunction(run_fn):
        return {"status": "failed", "error": "async run(ctx) is not supported in v0.1; use a synchronous run"}

    args = read_args()
    wants_args = _accepts_args(run_fn)

    def _invoke_run(ctx: JobCtx) -> object:
        model_job = "llm" in (meta.get("needs") or [])
        full_run = not isinstance(args, dict) or "node_uris" not in args
        layout = VaultLayout.resolve(instance, vault_root, config_root)
        with RunHistoryStore.open(layout.runs_db) as history, failure_run(retain=history.record_failure):
            prior: list[EntityRead] = failure_asks(ctx, meta["name"]) if model_job or full_run else []
            ready = [a for a in prior if model_job and _payload_code(a) == "no_provider"]
            result: object = run_fn(ctx, args if args is not None else {}) if wants_args else run_fn(ctx)
            resolve_failure_asks(ctx, ready)
            if (model_job and isinstance(ctx.llm, BudgetedLLM) and ctx.llm.completed) or (not model_job and full_run):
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
        with contextlib.ExitStack() as resources:
            ctx = _build_direct_ctx(
                meta,
                job=job_path.stem,
                instance=instance,
                vault_root=vault_root,
                config_root=config_root,
                resources=resources,
                config_for=config_for,
            )
            result = _invoke_run(ctx)
    return {"status": "success", "result": result}


def _failure_ask(job_path: Path, layout: VaultLayout, exc: Exception) -> str:
    meta = next(r.meta for r in discover(job_path.parent) if r.path == job_path and r.meta is not None)
    neutral: _JobMeta = {"name": meta.name, "needs": []}
    if SPOKE_URL_ENV in os.environ and SPOKE_TOKEN_ENV in os.environ:
        ctx, spoke = _build_loopback_ctx(neutral, instance=layout.instance, vault_root=layout.vault_root, config_root=layout.config_root)
        try:
            return ensure_failure_ask(ctx, meta.name, exc)
        finally:
            spoke.close()
    with contextlib.ExitStack() as resources:
        direct = _build_direct_ctx(
            neutral,
            job=meta.name,
            instance=layout.instance,
            vault_root=layout.vault_root,
            config_root=layout.config_root,
            resources=resources,
            job_paid=calls_agent(meta, layout.registry_path) if record_merge_on() else None,
        )
        return ensure_failure_ask(direct, meta.name, exc)


def _network_grace(job_path: Path, history: RunHistoryStore) -> bool:
    meta = next((r.meta for r in discover(job_path.parent) if r.path == job_path and r.meta is not None), None)
    name = meta.name if meta is not None else job_path.stem
    since = history.network_since(name)
    return since is None or datetime.now(UTC) - since < NETWORK_GRACE


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv:
        emit({"status": "failed", "error": "usage: python -m a2kay.jobsdk <job.py>"})
        return 2
    job_path = Path(argv[0])
    if SPOKE_URL_ENV in os.environ and SPOKE_TOKEN_ENV in os.environ:
        _ = die_with_parent(os.getppid())
    instance = os.environ.get("A2KAY_INSTANCE", "default")
    vault_root = Path(os.environ["A2KAY_VAULT"]) if "A2KAY_VAULT" in os.environ else Path.cwd()
    config_root = Path(os.environ["A2KAY_CONFIG"]) if os.environ.get("A2KAY_CONFIG") else None

    payload: dict[str, object]
    layout = VaultLayout.resolve(instance, vault_root, config_root)
    with RunHistoryStore.open(layout.runs_db) as history, failure_run(retain=history.record_failure):
        try:
            payload = run_job_file(job_path, instance=instance, vault_root=vault_root, config_root=config_root)
        except Exception as exc:  # noqa: BLE001
            payload = {"status": "failed", "error": f"{type(exc).__name__}: {exc}", "traceback": traceback.format_exc()}
            if isinstance(exc, A2KayError):
                payload["diagnostic"] = exc.to_envelope_dict()
            outage = network_failure(exc)
            if outage:
                payload["network_outage"] = True
            try:
                if not outage or not _network_grace(job_path, history):
                    payload["ask"] = _failure_ask(job_path, layout, exc)
            except Exception as notice_exc:  # noqa: BLE001
                payload["notice_error"] = f"{type(notice_exc).__name__}: {notice_exc}"

    emit(payload)
    return 0 if payload.get("status") == "success" else 1
