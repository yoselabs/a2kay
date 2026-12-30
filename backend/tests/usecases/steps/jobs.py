from __future__ import annotations

import asyncio
import contextlib
import importlib.util
import inspect
import json
import re
import socket
import sqlite3
from dataclasses import dataclass, replace
from datetime import datetime, timedelta, tzinfo
from pathlib import Path
from typing import TYPE_CHECKING, Self, override

import httpx
import pytest
from git_porcelain import RefTaken
from git_porcelain.testing import git
from pytest_bdd import given, parsers, then, when

from a2kay.core.events import ChangeEvent
from a2kay.core.typed_errors import A2KayError, InvalidArgumentError, ModelBudgetExceededError, VersionConflictError
from a2kay.core.vault.layout import VaultLayout
from a2kay.jobsdk import main as jobsdk
from a2kay.jobsdk.ctx import JobContext
from a2kay.jobsdk.main import _resolve_llm
from a2kay.services.history.sync.status import HistoryState, HistoryStatus
from a2kay.services.jobs import manifest as job_manifest
from a2kay.services.jobs.claimed_run import ClaimedRun
from a2kay.services.jobs.claims import ClaimStore, GitClaims, InMemoryClaims
from a2kay.services.jobs.history import JobRunResult, RunHistoryStore
from a2kay.services.jobs.manifest import JobMeta, bundled_jobs_dir, discover_all
from a2kay.services.jobs.runner import run_job
from a2kay.services.jobs.scheduler import JobScheduler
from a2kay.services.jobs.spawner import JobSpawner
from a2kay.services.jobs.status_notes import StatusNote, StatusNotes
from a2kay.services.llm.budget import BudgetedLLM, ModelAttempts
from a2kay.transport.spoke_auth import SPOKE_TOKEN_HEADER
from a2kay.wire.models import HistorySyncResult, JobRunReport
from tests._helpers import as_map, dig, maps

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator, Awaitable, Callable
    from types import ModuleType, SimpleNamespace

    from mcp_steps import JsonObject

    from a2kay.services.jobs.claims import Claim
    from a2kay.wire.models import JobStatusReport, WriteResult
    from tests.usecases.conftest import Agent

_UNITS = {"s": "seconds", "m": "minutes", "h": "hours", "d": "days"}


@when(parsers.parse('peer "{server}" last reported "{age}" ago and status fetching is "{fetch}"'))
def _peer_status(agent: Agent, server: str, age: str, fetch: str) -> None:
    note = StatusNote(
        server=server,
        format_version=2,
        written_at=agent.clock.now() - timedelta(hours=int(age.removesuffix("h"))),
    )

    def empty_commit(*_args: object, **_kwargs: object) -> str:
        return "local-token"

    def push_refs(*_args: object, **_kwargs: object) -> list[RefTaken]:
        return [RefTaken("refs/a2kay/status/harbor")]

    def run(_vault: Path, *args: str, **_kwargs: object) -> str:
        if fetch == "unavailable":
            message = "offline"
            raise OSError(message)
        if args[0] == "ls-remote":
            return f"peer-token\trefs/a2kay/status/{server}"
        if args[0] == "show":
            return note.model_dump_json()
        return ""

    with agent.monkeypatch.context() as patch:
        patch.setattr("git_porcelain.run_git", run)
        patch.setattr("git_porcelain.empty_commit", empty_commit)
        patch.setattr("git_porcelain.push_refs", push_refs)
        notes = StatusNotes(agent.vault, "harbor", now=agent.clock.now, remote=lambda _ambient: "origin")
        notes.exchange(StatusNote(server="harbor", format_version=2))
        agent.c.job_health.set_peers(notes.warnings())


@when(parsers.re(r'the job runner runs "(?P<name>[^"]+)" through (?P<execution>direct|loopback)'))
def _run_through(agent: Agent, name: str, execution: str) -> None:
    if execution == "direct":
        result = run_job(_layout(agent), name)
    else:
        spawner = JobSpawner(agent.c.layout, agent.c.leases)
        spoke_url = agent.extra.get("spoke_url")
        assert spoke_url is not None
        result = agent.runner.run(asyncio.to_thread(spawner.run, name, spoke_url=spoke_url))
    assert result.status == "success", result.error


@then(parsers.parse('the last {n:d} commits name job "{name}" and one fresh run'))
def _commits_name_job_run(agent: Agent, n: int, name: str) -> None:
    principals = git(agent.vault, "log", f"-{n}", "--format=%(trailers:key=A2kay-Principal,valueonly)").split()
    runs = git(agent.vault, "log", f"-{n}", "--format=%(trailers:key=A2kay-Job-Run,valueonly)").split()
    assert principals == [f"job:{name}"] * n
    assert len(runs) == n
    assert len(set(runs)) == 1
    assert re.fullmatch(r"[0-9a-f]{12}", runs[0])
    assert runs[0] != agent.extra.get("last job run")
    agent.extra["last job run"] = runs[0]


def _layout(agent: Agent) -> VaultLayout:
    from tests.usecases.conftest import INSTANCE  # noqa: PLC0415

    return VaultLayout.resolve(INSTANCE, agent.vault)


def job_runs(agent: Agent, name: str) -> list[JsonObject]:
    db = _layout(agent).runs_db
    if not db.exists():
        return []
    with contextlib.closing(sqlite3.connect(db)) as conn:
        rows = conn.execute("SELECT status, result, error FROM job_runs WHERE name = ? ORDER BY finished_at", [name]).fetchall()
    return [{"status": s, "result": None if r is None else json.loads(r), "error": e} for s, r, e in rows]


def _scheduler_service(agent: Agent) -> Callable[[SimpleNamespace], Awaitable[None]]:

    async def service(ctx: SimpleNamespace) -> None:
        c = agent.c
        history = RunHistoryStore.open(c.layout.runs_db)
        spawner = JobSpawner(c.layout, c.leases, registered=c.ontology.names)
        scheduler = JobScheduler(
            layout=c.layout,
            spawner=spawner,
            history=history,
            spoke_url=ctx.internal_url,
            now=agent.clock.now,
            registered=c.ontology.names,
            job_flow=c.admin_router.job_flow,
        )
        agent.extra["scheduler"], agent.extra["spoke_url"] = scheduler, ctx.internal_url
        try:
            with c.events.subscribed(scheduler.on_change):
                await asyncio.Event().wait()
        finally:
            await scheduler.drain()
            scheduler.close()
            history.close()

    return service


async def wait_until(predicate: Callable[[], object], within: float = 30.0, step: float = 0.01) -> None:
    deadline = asyncio.get_running_loop().time() + within
    while not predicate():
        assert asyncio.get_running_loop().time() < deadline, f"not within {within}s: {predicate}"
        await asyncio.sleep(step)


@given("the vault is served with its job runtime")
def _served_with_jobs(agent: Agent) -> None:
    agent.serve(services=(_scheduler_service(agent),), enable_spoke=True)
    agent.session()
    agent.runner.run(wait_until(lambda: "scheduler" in agent.extra))


def _scheduler(agent: Agent) -> JobScheduler:
    scheduler = agent.extra.get("scheduler")
    assert isinstance(scheduler, JobScheduler), "the vault is not served with its job runtime"
    return scheduler


@when(parsers.re(r"the scheduler (?P<step>ticks|finishes its runs)"))
def _scheduler_step(agent: Agent, step: str) -> None:
    scheduler = _scheduler(agent)

    async def go() -> None:
        if step == "ticks":
            await scheduler.tick()
        await scheduler.drain()

    agent.runner.run(go())


def _instant(value: object) -> float:
    assert isinstance(value, int | float), f"not a point in time: {value!r}"
    return value


def duration(text: str) -> timedelta:
    match = re.fullmatch(r"(\d+)([smhd])", text)
    assert match, f"not a duration: {text}"
    return timedelta(**{_UNITS[match.group(2)]: int(match.group(1))})


class _ShiftedDatetime(datetime):
    offset = timedelta(0)

    @override
    @classmethod
    def now(cls, tz: tzinfo | None = None) -> Self:
        moved = datetime.now(tz) + cls.offset
        return cls.combine(moved.date(), moved.timetz())


@given(parsers.parse('the clock moves on "{amount}"'))
@when(parsers.parse('the clock moves on "{amount}"'))
def _clock_moves(agent: Agent, amount: str) -> None:
    import a2kay.routers.entity_create as entity_router  # noqa: PLC0415
    import a2kay.services.files.store as file_store  # noqa: PLC0415

    agent.clock.offset += duration(amount)
    shifted = type("ShiftedDatetime", (_ShiftedDatetime,), {"offset": agent.clock.offset})
    agent.monkeypatch.setattr(entity_router, "datetime", shifted)
    agent.monkeypatch.setattr(file_store, "datetime", shifted)


@given(parsers.parse('the job "{name}" has failed {count:d} consecutive times'))
def _failed_runs(agent: Agent, name: str, count: int) -> None:
    with RunHistoryStore.open(agent.c.layout.runs_db) as history:
        for _ in range(count):
            at = agent.clock.now()
            history.record(JobRunResult(name, "failed", 1, error="Fictional input unavailable"), started_at=at, finished_at=at)
    _clock_moves(agent, "31s")


@given(parsers.parse('the job "{name}" has run history:'))
def _run_history(agent: Agent, name: str, docstring: str) -> None:
    with RunHistoryStore.open(agent.c.layout.runs_db) as history:
        for row in maps(json.loads(docstring)):
            at = datetime.fromisoformat(str(row["at"]))
            history.record(JobRunResult(name, str(row["status"]), 1, result=row.get("result")), started_at=at, finished_at=at)
    _clock_moves(agent, "31s")


@given("the scheduled model providers are ready")
def _ready_providers(agent: Agent, request: pytest.FixtureRequest) -> None:
    request.getfixturevalue("ready_model_providers")
    _clock_moves(agent, "181s")


@given(parsers.parse('the job "{name}" last returned:'))
def _completed_run(agent: Agent, name: str, docstring: str) -> None:
    at = agent.clock.now()
    with RunHistoryStore.open(agent.c.layout.runs_db) as history:
        history.record(JobRunResult(name, "success", 1, result=json.loads(docstring)), started_at=at, finished_at=at)
    _clock_moves(agent, "31s")


@given(parsers.parse('sync reports "{state}"'))
def _sync_reports(agent: Agent, state: HistoryState) -> None:
    stopped = state != "ok"
    status = HistoryStatus(
        state=state,
        alerts=(state,) if stopped else (),
        unpushed=2 if stopped else 0,
        conflicted=("Projects/harbor/README.md",) if stopped else (),
        checked_at=agent.clock.now().isoformat(),
        stopped_since=agent.clock.now().isoformat() if stopped else None,
    )
    agent.c.layout.history_status_path.write_text(status.to_json())


def _load_job(agent: Agent, name: str) -> ModuleType:
    for record in discover_all(agent.c.layout.jobs_dir):
        if record.meta is not None and record.meta.name == name:
            spec = importlib.util.spec_from_file_location(f"usecase_job_{name.replace('-', '_')}", record.path)
            assert spec is not None
            assert spec.loader is not None
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            return module
    msg = f"no job {name!r} in {agent.c.layout.jobs_dir}"
    raise AssertionError(msg)


@given(parsers.parse('only the bundled jobs "{names}" run'))
def _only_bundled(agent: Agent, names: str) -> None:
    shipped = (bundled_jobs_dir(), *job_manifest.pack_jobs_dirs())
    only = agent.root / "bundled-jobs-held-to"
    only.mkdir(exist_ok=True)
    for name in (n.strip() for n in names.split(",")):
        stem = name.replace("-", "_")
        source = next(folder / f"{stem}.py" for folder in shipped if (folder / f"{stem}.py").exists())
        (only / f"{stem}.py").write_bytes(source.read_bytes())
    agent.monkeypatch.setattr(job_manifest, "bundled_jobs_dir", lambda: only)
    agent.monkeypatch.setattr(job_manifest, "pack_jobs_dirs", list)


@given(parsers.parse('the next job update fails with "{error}"'))
def _next_update_fails(agent: Agent, error: str) -> None:
    failure = {"version conflict": VersionConflictError, "invalid argument": InvalidArgumentError}[error]
    update = JobContext.update

    def refused(ctx: JobContext, **kwargs: object) -> WriteResult:
        agent.monkeypatch.setattr(JobContext, "update", update)
        msg = "write refused"
        raise failure(msg)

    agent.monkeypatch.setattr(JobContext, "update", refused)


@given("the owner updates a record during the next model call with:")
def _edit_during_completion(agent: Agent, docstring: str) -> None:
    complete = BudgetedLLM.complete

    def edited(llm: BudgetedLLM, prompt: str, *, model: str | None = None) -> str:
        agent.monkeypatch.setattr(BudgetedLLM, "complete", complete)
        answer = complete(llm, prompt, model=model)
        agent.ok("update", agent.prepare("update", json.loads(docstring)), actor="the owner")
        return answer

    agent.monkeypatch.setattr(BudgetedLLM, "complete", edited)


@given(parsers.parse('the job "{name}" runs with:'))
@when(parsers.parse('the job "{name}" runs with:'))
def _job_runs(agent: Agent, name: str, docstring: str, *, sdk: bool = False) -> None:
    agent.session()
    agent.monkeypatch.setenv("A2KAY_VAULT", str(agent.vault))
    c = agent.c
    module = _load_job(agent, name)
    args = json.loads(docstring)
    takes_args = len(inspect.signature(module.run).parameters) > 1
    try:
        llm = _resolve_llm(c.layout, module.__a2kay_job__, name)
        ctx = JobContext(
            entity_router=c.entity_router,
            graph_router=c.graph_router,
            meta_router=c.meta_router,
            search_router=c.search_router,
            job=name,
            llm=llm,
        )
        out = _run_sdk(agent, module, ctx, args) if sdk else module.run(ctx, args) if takes_args else module.run(ctx)
    except A2KayError as exc:
        agent.last = None
        agent.error = {"code": exc.code, "message": str(exc)}
        return
    agent.last, agent.error = out, None


def _run_sdk(agent: Agent, module: ModuleType, ctx: JobContext, args: dict[str, object]) -> JsonObject:
    assert module.__file__ is not None
    agent.monkeypatch.setattr(jobsdk, "read_args", lambda: args)

    def direct(*_a: object, **_k: object) -> JobContext:
        return ctx

    agent.monkeypatch.setattr(jobsdk, "_build_direct_ctx", direct)
    return as_map(
        jobsdk.run_job_file(
            Path(module.__file__), instance=agent.c.layout.instance, vault_root=agent.vault, config_root=agent.c.layout.config_root
        )["result"],
    )


@when(parsers.parse('the job "{name}" runs through its SDK with:'))
def _sdk_runs(agent: Agent, name: str, docstring: str) -> None:
    _job_runs(agent, name, docstring, sdk=True)


@when(parsers.re(r'a caller reaches the spoke with (?:lease "(?P<token>[^"]+)"|the lease the last run of "(?P<job>[^"]+)" returned)'))
def _reach_spoke(agent: Agent, token: str | None, job: str | None) -> None:
    if job is not None:
        runs = job_runs(agent, job)
        assert runs, f"{job} never ran"
        token = str(dig(runs[-1], "result", "lease"))
    url = agent.extra["spoke_url"]

    async def post() -> int:
        async with httpx.AsyncClient() as client:
            body = {"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}}
            headers = {SPOKE_TOKEN_HEADER: str(token), "accept": "application/json, text/event-stream"}
            return (await client.post(url, json=body, headers=headers)).status_code

    agent.extra["spoke status"] = agent.runner.run(post())


@then(parsers.re(r'at most (?P<n>\d+) of the jobs "(?P<names>[^"]+)" ran at the same time'))
def _at_most(agent: Agent, n: str, names: str) -> None:
    spans: list[tuple[float, float]] = []
    for name in names.split(", "):
        runs = job_runs(agent, name)
        assert runs, f"{name} never ran"
        spans.append((_instant(dig(runs[-1], "result", "start")), _instant(dig(runs[-1], "result", "end"))))
    for start, _ in spans:
        inside = sum(1 for s, e in spans if s <= start < e)
        assert inside <= int(n), f"{inside} runs overlap at {start}: {spans}"


@given(parsers.re(r"(?P<inbox>an|no|a) (?P<which>inbox|calls) folder is set"))
def _inbox(agent: Agent, inbox: str, which: str) -> None:
    variable, name = ("A2KAY_INBOX_DIR", "Inbox") if which == "inbox" else ("A2KAY_CALLS_DIR", "Calls")
    if inbox == "no":
        agent.monkeypatch.delenv(variable, raising=False)
        return
    folder = agent.root / name
    folder.mkdir(exist_ok=True)
    agent.monkeypatch.setenv(variable, str(folder))


@when(parsers.parse('the owner answers the ask "{title}" with "{answer}"'))
def _answer(agent: Agent, title: str, answer: str) -> None:
    found = agent.ok("find", {"type": "ask"}, actor="the owner")
    refs = [row["ref"] for row in maps(found["items"]) if row.get("title") == title]
    assert len(refs) == 1, f"no single ask {title!r}: {found['items']}"
    agent.ok("update", agent.prepare("update", {"ref": refs[0], "fields": {"answer": answer}}), actor="the owner")


@dataclass
class _ClaimRequest:
    name: str
    report: JobRunReport | None = None


@given(parsers.parse('the shared-record job "{name}" is claimed by another server'), target_fixture="claim_request")
def _claimed_job(agent: Agent, name: str) -> _ClaimRequest:
    layout = agent.c.layout
    layout.jobs_dir.mkdir(parents=True, exist_ok=True)
    (layout.jobs_dir / f"{name}.py").write_text(
        f"__a2kay_job__ = {{'name': {name!r}, 'schedule': '30s'}}\ndef run(ctx):\n    raise AssertionError('must not run')\n",
        encoding="utf-8",
    )
    agent.runner.run(agent.c.admin_router.trust_vault())
    store = ClaimStore()
    peer = InMemoryClaims(store)
    agent.runner.run(peer.take(name, "island"))

    async def sync() -> HistorySyncResult:
        msg = "held job must not sync"
        raise AssertionError(msg)

    flow = ClaimedRun(claims=InMemoryClaims(store), sync=sync, registry_path=layout.registry_path, server="harbor")
    agent.c.admin_router.job_flow = flow
    records = [record for record in discover_all(layout.jobs_dir) if record.meta is not None and record.meta.name == name]

    def discover(_jobs_dir: Path) -> list[job_manifest.JobRecord]:
        return records

    agent.monkeypatch.setattr("a2kay.services.jobs.scheduler.discover_all", discover)
    return _ClaimRequest(name)


@when(parsers.parse('the coordinated job is requested through "{path}"'))
def _request_coordinated_job(agent: Agent, claim_request: _ClaimRequest, path: str, caplog: pytest.LogCaptureFixture) -> None:
    name = claim_request.name
    admin = agent.c.admin_router
    caplog.set_level("INFO", logger="a2kay.services.jobs.scheduler")

    @contextlib.asynccontextmanager
    async def spoke() -> AsyncGenerator[str]:
        msg = "held job must not open a spoke"
        raise AssertionError(msg)
        yield ""

    async def go() -> None:
        if path != "scheduled":
            admin.job_spoke = spoke if path == "loopback" else None
            claim_request.report = await admin.run_job(name=name)
            return
        with RunHistoryStore.open(agent.c.layout.runs_db) as history:
            scheduler = JobScheduler(
                layout=agent.c.layout,
                spawner=JobSpawner(agent.c.layout, agent.c.leases),
                history=history,
                spoke_url="http://spoke/mcp/",
                now=agent.clock.now,
                job_flow=admin.job_flow,
            )
            try:
                await scheduler.tick()
                await scheduler.drain()
            finally:
                scheduler.close()

    agent.runner.run(go())


@then("the coordinated job reports its holder without recording a run")
def _coordinated_job_skipped(agent: Agent, claim_request: _ClaimRequest, caplog: pytest.LogCaptureFixture) -> None:
    name = claim_request.name
    report = claim_request.report
    if isinstance(report, JobRunReport):
        assert report.status == "skipped"
        assert report.error is not None
        assert "island" in report.error
    else:
        assert any(name in record.message and "skipped" in record.message for record in caplog.records)
    with RunHistoryStore.open(agent.c.layout.runs_db) as history:
        assert history.last(name) is None
    status = agent.runner.run(agent.c.admin_router.job_status(name=name))
    assert status.found is False
    assert status.waiting_reason == "held by server island"


@dataclass
class _RetriedJob:
    waiting: JobStatusReport
    finished: JobStatusReport
    reason: str


def _outage_remote(agent: Agent, source: str, remote_url: str) -> None:
    if source == "sync":
        return
    agent.monkeypatch.delenv("A2KAY_HISTORY_REMOTE", raising=False)
    if source == "known-claim":
        remote = agent.root / "claims.git"
        git(agent.root, "init", "--bare", "-b", "main", str(remote))
        git(agent.vault, "remote", "add", "origin", str(remote))
    else:
        git(agent.vault, "remote", "add", "origin", remote_url)
    branch = git(agent.vault, "symbolic-ref", "--short", "HEAD").strip()
    git(agent.vault, "config", f"branch.{branch}.remote", "origin")
    git(agent.vault, "config", f"branch.{branch}.merge", f"refs/heads/{branch}")


@when(parsers.parse('a scheduled "{provider}" job retries during a record-merge outage at "{source}"'), target_fixture="retried_job")
def _scheduled_outage(agent: Agent, provider: str, source: str, ready_model_providers: None) -> _RetriedJob:
    agent.monkeypatch.setenv("A2KAY_SYNC_MERGE", "records")
    layout = agent.c.layout
    name = "offline-digest"
    (layout.jobs_dir / f"{name}.py").write_text(
        f"__a2kay_job__ = {{'name': {name!r}, 'schedule': '7d', 'needs': ['llm'], "
        f"'llm_provider': {provider!r}, 'timeout_seconds': 900}}"
        "\ndef run(ctx):\n    return {}\n",
        encoding="utf-8",
    )
    clock = [0.0]
    claims = InMemoryClaims() if source == "sync" else GitClaims(agent.vault)
    calls: list[str] = []

    class Spawner:
        def run(self, name: str, *, spoke_url: str, args: dict[str, object] | None = None) -> JobRunResult:
            if name == "offline-digest":
                calls.append(name)
            return JobRunResult(name=name, status="success", duration_ms=1)

    async def sync() -> HistorySyncResult:
        assert source != "claims"
        if source == "known-claim":
            await agent.c.admin_router.job_flow.refresh_claims()
        return HistorySyncResult(state="offline" if source == "sync" else "ok", pushed=source != "sync")

    async def go() -> _RetriedJob:
        flow = ClaimedRun(claims=claims, sync=sync, registry_path=layout.registry_path, clock=lambda: clock[0])
        agent.c.admin_router.job_flow = flow
        if source == "known-claim":
            await claims.take(name, "island")
            observed = await flow.run(
                JobMeta(name="observe-claims"), lambda: asyncio.to_thread(Spawner().run, "observe-claims", spoke_url="http://spoke/mcp/")
            )
            assert observed.status == "success"
            git(agent.vault, "remote", "set-url", "origin", remote_url)
        with RunHistoryStore.open(layout.runs_db) as history:
            scheduler = JobScheduler(
                layout=layout, spawner=Spawner(), history=history, spoke_url="http://spoke/mcp/", now=agent.clock.now, job_flow=flow
            )
            try:
                await scheduler.tick()
                await scheduler.drain()
                waiting = await agent.c.admin_router.job_status(name=name)
                assert waiting.waiting_reason is not None
                assert ("island" if source == "known-claim" else "10 minutes") in waiting.waiting_reason
                clock[0] = 599
                await scheduler.tick()
                await scheduler.drain()
                assert (await agent.c.admin_router.job_status(name=name)).waiting_reason == waiting.waiting_reason
                assert calls == []
                assert history.last(name) is None
                clock[0] = 600
                await scheduler.tick()
                await scheduler.drain()
                if source == "known-claim":
                    assert calls == []
                    assert (await agent.c.admin_router.job_status(name=name)).waiting_reason == waiting.waiting_reason
                    clock[0] = 1199
                    await scheduler.tick()
                    await scheduler.drain()
                    assert calls == []
                    clock[0] = 1200
                    await scheduler.tick()
                    await scheduler.drain()
                assert calls == [name]
                if source == "sync":
                    assert await claims.list() == []
                else:
                    assert git(agent.vault, "for-each-ref", "refs/a2kay/claims/") == ""
                finished = await agent.c.admin_router.job_status(name=name)
                await scheduler.tick()
                await scheduler.drain()
                assert calls == [name]
                return _RetriedJob(waiting, finished, "island" if source == "known-claim" else "offline")
            finally:
                scheduler.close()

    with socket.socket() as unreachable:
        unreachable.bind(("127.0.0.1", 0))
        remote_url = f"git://127.0.0.1:{unreachable.getsockname()[1]}/vault.git"
        _outage_remote(agent, source, remote_url)
        return agent.runner.run(go())


class _PausedClaims(InMemoryClaims):
    def __init__(self, store: ClaimStore, name: str) -> None:
        super().__init__(store)
        self.name = name
        self.preparing = asyncio.Event()
        self.resume = asyncio.Event()

    @override
    async def take(self, job: str, holder: str) -> Claim:
        if job == self.name and not self.resume.is_set():
            self.preparing.set()
            await self.resume.wait()
        return await super().take(job, holder)


def _triggered_job(layout: VaultLayout, name: str, interval: str | None) -> None:
    (layout.jobs_dir / f"{name}.py").write_text(
        f"__a2kay_job__ = {{'name': {name!r}, 'schedule': {interval!r}, 'triggers': ['project.*'], "
        "'needs': ['llm'], 'llm_provider': 'codex-cli'}\ndef run(ctx, args):\n    return args\n",
        encoding="utf-8",
    )


@when(
    parsers.parse('a triggered job blocked by "{blocker}" retries with "{schedule}" scheduling'),
    target_fixture="retried_job",
)
def _retry_triggered_job(agent: Agent, blocker: str, schedule: str, ready_model_providers: None) -> _RetriedJob:
    layout, name = agent.c.layout, "retained-inputs"
    interval = None if schedule == "none" else schedule
    _triggered_job(layout, name, interval)
    calls: list[dict[str, object] | None] = []
    clock = [agent.clock.now()]
    reachable = False

    class Spawner:
        def run(self, name: str, *, spoke_url: str, args: dict[str, object] | None = None) -> JobRunResult:
            if name == "retained-inputs":
                calls.append(args)
            return JobRunResult(name=name, status="success", duration_ms=1, result=args)

    async def sync() -> HistorySyncResult:
        return HistorySyncResult(state="ok" if reachable else "offline", pushed=reachable)

    async def go() -> _RetriedJob:
        nonlocal reachable
        store = ClaimStore()
        claims = _PausedClaims(store, name)
        peer = None
        if blocker == "holder":
            peer = await InMemoryClaims(store).take(name, "island")
        flow = ClaimedRun(claims=claims, sync=sync, registry_path=layout.registry_path, server="harbor")
        agent.c.admin_router.job_flow = flow
        with RunHistoryStore.open(layout.runs_db) as history:
            previous = JobRunResult(name=name, status="failed", duration_ms=7, error="previous run failed")
            if interval is not None:
                history.record(previous, started_at=clock[0], finished_at=clock[0])
            scheduler = JobScheduler(
                layout=layout, spawner=Spawner(), history=history, spoke_url="http://spoke/mcp/", now=lambda: clock[0], job_flow=flow
            )
            event = ChangeEvent(
                type_="project", id="first", uri="kay://entity/project/first", op="created", instance="kay-demo", at=clock[0]
            )
            try:
                scheduler.on_change(event)
                async with asyncio.timeout(1):
                    await claims.preparing.wait()
                scheduler.on_change(replace(event, id="second", uri="kay://entity/project/second"))
                claims.resume.set()
                await scheduler.drain()
                waiting = await agent.c.admin_router.job_status(name=name)
                assert calls == []
                assert waiting.found is (interval is not None)
                if interval is not None:
                    assert waiting.status == "failed"
                    assert waiting.error == previous.error
                scheduler.on_change(event)
                scheduler.on_change(replace(event, id="third", uri="kay://entity/project/third"))
                await scheduler.drain()
                assert calls == []
                if peer is not None:
                    assert await claims.release(peer)
                reachable = True
                attempts = ModelAttempts(layout.runs_db, clock=lambda: clock[0])
                with pytest.raises(ModelBudgetExceededError):
                    attempts.reserve(name, 0)
                scheduler.on_change(replace(event, id="fourth", uri="kay://entity/project/fourth"))
                await scheduler.drain()
                await scheduler.tick()
                await scheduler.drain()
                assert calls == []
                clock[0] += timedelta(days=1)
                await scheduler.tick()
                await scheduler.drain()
                assert calls == [
                    {"node_uris": [event.uri, "kay://entity/project/second", "kay://entity/project/third", "kay://entity/project/fourth"]}
                ]
                finished = await agent.c.admin_router.job_status(name=name)
                await scheduler.tick()
                await scheduler.drain()
                assert len(calls) == 1
                return _RetriedJob(waiting, finished, "island" if blocker == "holder" else "10 minutes")
            finally:
                scheduler.close()

    return agent.runner.run(go())


@then("the owner sees the waiting reason until the retained inputs run")
def _waiting_clears_after_run(retried_job: _RetriedJob) -> None:
    assert retried_job.waiting.waiting_reason is not None
    assert retried_job.reason in retried_job.waiting.waiting_reason
    assert retried_job.finished.waiting_reason is None
    assert retried_job.finished.found is True
    assert retried_job.finished.status == "success"
