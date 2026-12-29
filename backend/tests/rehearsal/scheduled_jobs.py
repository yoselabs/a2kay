from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING

from git_porcelain.testing import git

from a2kay.services.jobs.history import JobRunResult, RunHistoryStore
from a2kay.services.jobs.manifest import JobMeta, discover_all
from a2kay.services.jobs.scheduler import JobScheduler
from tests.rehearsal.rig import Rig, execute, head, meta

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable

    import pytest


class SchedulerProbe:
    def __init__(self, rig: Rig, provider: str, monkeypatch: pytest.MonkeyPatch) -> None:
        self.rig = rig
        self.seconds = 0.0
        self.ran: list[float] = []
        self.attempts: list[float] = []
        self.reports: list[tuple[float, JobRunResult]] = []
        self.samples: list[tuple[float, int]] = []
        self.errors: list[Exception] = []
        self._loop: asyncio.AbstractEventLoop | None = None
        self.meta = meta(provider=provider).model_copy(update={"schedule": "1d", "timeout_seconds": 900})
        path = rig.left.layout.jobs_dir / f"{self.meta.name}.py"
        path.parent.mkdir(parents=True, exist_ok=True)
        source = (
            f"__a2kay_job__ = {self.meta.model_dump()!r}\ndef run(ctx):\n    raise RuntimeError('scheduler execution seam was bypassed')\n"
        )
        path.write_text(source, encoding="utf-8")
        git(rig.left.layout.vault_root, "add", str(path.relative_to(rig.left.layout.vault_root)))
        git(rig.left.layout.vault_root, "commit", "-qm", "install fictional scheduled rehearsal job")
        assert rig.sync(rig.left).state == "ok"
        assert rig.sync(rig.right).state == "ok"
        assert head(rig.left) == head(rig.right)
        rig.base = head(rig.right)
        records = [r for r in discover_all(rig.right.layout.jobs_dir) if r.meta is not None and r.meta.schedule is not None]
        assert len(records) == 1
        assert records[0].valid
        assert records[0].meta == self.meta
        flow = rig.right.admin_router.job_flow
        monkeypatch.setattr(flow, "_clock", lambda: self.seconds)
        real_run = flow.run

        async def observed_run(job: JobMeta, run: Callable[[], Awaitable[JobRunResult]], *, watch: bool = False) -> JobRunResult:
            assert watch
            assert job == self.meta
            self.attempts.append(self.seconds)
            try:
                result = await real_run(job, run, watch=watch)
            except Exception as exc:
                self.errors.append(exc)
                raise
            self.reports.append((self.seconds, result))
            return result

        monkeypatch.setattr(flow, "run", observed_run)
        self.history = RunHistoryStore.open(rig.right.layout.runs_db)
        self.scheduler = JobScheduler(
            layout=rig.right.layout,
            spawner=self,
            history=self.history,
            spoke_url="http://rehearsal.invalid/mcp/",
            now=self.now,
            registered=rig.right.ontology.names,
            job_flow=flow,
            max_concurrent=1,
        )

    def now(self) -> datetime:
        return datetime(2027, 1, 1, tzinfo=UTC) + timedelta(seconds=self.seconds)

    def run(self, name: str, *, spoke_url: str, args: dict[str, object] | None = None) -> JobRunResult:
        assert name == self.meta.name
        assert spoke_url == "http://rehearsal.invalid/mcp/"
        assert args is None
        assert self._loop is not None
        future = asyncio.run_coroutine_threadsafe(
            execute(self.rig.right, name, {"country": "Offline result"}, created="offline-followup"), self._loop
        )
        result = future.result(timeout=10)
        self.ran.append(self.seconds)
        return result

    async def tick(self, seconds: float) -> None:
        assert seconds >= self.seconds
        self.seconds = seconds
        self._loop = asyncio.get_running_loop()
        expected = int(self.history.last(self.meta.name) is None)
        before = len(self.attempts)
        await self.scheduler.tick()
        dispatched = tuple(self.scheduler._tasks)
        assert len(dispatched) == expected, "real tick did not dispatch the due job"
        await self.scheduler.drain()
        for task in dispatched:
            assert task.done()
            assert not task.cancelled()
            assert task.exception() is None
        assert self.errors == [], "scheduler swallowed a rig or product exception"
        assert len(self.attempts) == before + expected
        assert len(self.reports) == len(self.attempts)
        assert not self.scheduler._in_flight
        assert not self.scheduler._tasks
        if self.ran:
            row = self.history.last(self.meta.name)
            assert row is not None
            assert row.status == "success"
        self.samples.append((seconds, len(self.ran)))

    def assert_saved_locally(self) -> None:
        assert head(self.rig.right) != self.rig.base
        assert git(self.rig.remote, "rev-parse", "main").strip() == self.rig.base
        assert self.rig.fields(self.rig.right)["country"] == "Offline result"
        assert (self.rig.right.layout.vault_root / "Notes/offline-followup.md").is_file()
        assert git(self.rig.right.layout.vault_root, "status", "--porcelain") == ""

    def close(self) -> None:
        self.scheduler.close()
        self.history.close()
