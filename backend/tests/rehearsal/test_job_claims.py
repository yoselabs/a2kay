from __future__ import annotations

import asyncio
from asyncio import run
from types import SimpleNamespace
from typing import TYPE_CHECKING

import pytest

from a2kay.services.jobs import claimed_run
from tests.rehearsal.rig import ClaimsRuleUnmetError, OfflineRuleUnmetError, Rig, execute, head, meta

if TYPE_CHECKING:
    from a2kay.services.jobs.claims import Claim
    from a2kay.services.jobs.history import JobRunResult

pytestmark = [pytest.mark.slow, pytest.mark.git]


async def compete(rig: Rig) -> tuple[list[str], list[str]]:
    started, release = asyncio.Event(), asyncio.Event()
    ran: list[str] = []

    async def first() -> JobRunResult:
        result = await execute(rig.left, "rehearsal-job", {"country": "Harborland"})
        ran.append("harbor")
        started.set()
        await release.wait()
        return result

    async def second() -> JobRunResult:
        result = await execute(rig.right, "rehearsal-job", {"website": "https://island.invalid"})
        ran.append("island")
        return result

    task = asyncio.create_task(rig.left.admin_router.job_flow.run(meta(), first))
    waiter = asyncio.create_task(started.wait())
    done, _ = await asyncio.wait({task, waiter}, return_when=asyncio.FIRST_COMPLETED)
    if task in done:
        waiter.cancel()
        await task
        pytest.fail("first job never reached the execution seam")
    try:
        report = await rig.right.admin_router.job_flow.run(meta(), second)
        assert head(rig.left) != rig.base
    finally:
        release.set()
        result = await task
    return ran, [result.status, report.status]


def test_online_claim_factory_runs_once_shared_store_standin_is_not_real_server_evidence(rig: Rig) -> None:
    ran, statuses = run(compete(rig))
    assert ran == ["harbor"]
    assert statuses == ["success", "skipped"]
    assert head(rig.right) == rig.base
    rig.converge()
    for c in (rig.left, rig.right):
        assert rig.fields(c)["country"] == "Harborland"
        assert rig.fields(c)["website"] == "https://acme.invalid"


@pytest.mark.parametrize("rig", ["native"], indirect=True)
@pytest.mark.xfail(
    strict=True,
    raises=ClaimsRuleUnmetError,
    reason="Git claims wiring missing: real AdminRouters own separate InMemoryClaims; both claiming jobs run",
)
def test_native_server_wiring_runs_the_same_claiming_job_once(rig: Rig) -> None:
    ran, statuses = run(compete(rig))
    if len(ran) != 1:
        message = f"native wiring executed on {ran}, statuses={statuses}"
        raise ClaimsRuleUnmetError(message)
    assert statuses == ["success", "skipped"]


@pytest.mark.parametrize("provider", ["claude-code-cli", "codex-cli"])
@pytest.mark.xfail(
    strict=True,
    raises=OfflineRuleUnmetError,
    reason="offline retry rule missing: paid job skips immediately, without ten-minute retry or local saved result",
)
def test_unreachable_remote_retries_ten_minutes_then_saves_paid_job_locally(
    rig: Rig, monkeypatch: pytest.MonkeyPatch, provider: str
) -> None:
    rig.offline(rig.right)
    elapsed = [0.0]
    attempts: list[float] = []
    flow = rig.right.admin_router.job_flow
    flow._clock = lambda: elapsed[0]
    take = flow._claims.take

    async def timed_take(job: str, holder: str) -> Claim:
        attempts.append(elapsed[0])
        return await take(job, holder)

    async def sleep(seconds: float) -> None:
        assert seconds > 0
        elapsed[0] += seconds
        assert elapsed[0] <= 660, "retry exceeded the owner's ten-minute budget"

    monkeypatch.setattr(flow._claims, "take", timed_take)
    monkeypatch.setattr(claimed_run, "asyncio", SimpleNamespace(sleep=sleep), raising=False)
    before = head(rig.right)
    remote_before = head(rig.left)

    async def job() -> JobRunResult:
        return await execute(rig.right, "rehearsal-job", {"country": "Offline result"}, created="offline-followup")

    report = run(flow.run(meta(provider=provider), job))
    assert attempts, "claim protocol was bypassed"
    assert head(rig.left) == remote_before
    if report.status != "success" or not 540 <= elapsed[0] <= 660 or len(attempts) < 2:
        message = (
            f"status={report.status}, reason={report.error}, virtual seconds={elapsed[0]}, "
            f"claim attempts={attempts}, local head changed={head(rig.right) != before}"
        )
        raise OfflineRuleUnmetError(message)
    assert head(rig.right) != before
    assert rig.fields(rig.right)["country"] == "Offline result"
    assert run(rig.right.entity_router.read(ref="note/offline-followup")).meta.version
    assert rig.sync(rig.right).state == "offline"


@pytest.mark.parametrize("provider", ["claude-code-cli", "codex-cli"])
def test_previously_observed_other_server_claim_blocks_paid_job_during_outage(rig: Rig, provider: str) -> None:
    left, right = rig.left.admin_router.job_flow, rig.right.admin_router.job_flow
    claim = run(left._claims.take("rehearsal-job", left._server))
    assert claim.holder == left._server
    assert run(right._claims.list()) == [claim]
    ran = []

    async def job() -> JobRunResult:
        ran.append("island")
        return await execute(rig.right, "rehearsal-job", {"country": "Must not run"})

    known = run(right.run(meta(provider=provider), job))
    assert known.status == "skipped"
    assert known.error is not None
    assert left._server in known.error
    rig.offline(rig.right)
    before = head(rig.right)
    report = run(right.run(meta(provider=provider), job))
    assert report.status == "skipped"
    assert ran == []
    assert head(rig.right) == before
    assert run(left._claims.list()) == [claim]
