"""The Problems digest's cache and counts (a2kay-lsdg.16): a reply never waits on the whole-vault work after the first one."""

from __future__ import annotations

import asyncio

from a2kay.services.problems_digest import DigestCache, job_states, severity_counts
from a2kay.wire.models import ProblemsDigest, SchemaFindingRow, ValidateVaultReport

_AT = "2026-01-15T09:30:00Z"


def _digest(broken: int) -> ProblemsDigest:
    return ProblemsDigest.model_validate(
        {
            "findings": {"block": 0, "warn": 0, "info": 0, "checked_at": _AT},
            "broken_refs": {"count": broken, "checked_at": _AT},
            "jobs": {"checked_at": _AT},
            "pending": {"count": 0, "checked_at": _AT},
            "embedding": {"total": 0, "embedded": 0, "pending": 0, "skipped": 0, "percent": 0, "checked_at": _AT},
        }
    )


def test_findings_are_counted_by_severity_and_an_unknown_severity_is_a_warning() -> None:
    report = ValidateVaultReport(
        schema_findings=[
            SchemaFindingRow(type="task", check="a", reason="r", severity="block"),
            SchemaFindingRow(type="task", check="b", reason="r", severity="info"),
            SchemaFindingRow(type="task", check="c", reason="r", severity="warn"),
            SchemaFindingRow(type="task", check="d", reason="r", severity="odd"),
        ]
    )
    counts = severity_counts(report, _AT)
    assert (counts.block, counts.warn, counts.info) == (1, 2, 1)


def test_jobs_are_counted_by_the_state_of_their_last_run() -> None:
    states = job_states({"a": "success", "b": "failed", "c": None, "d": "success", "e": "invalid"}, _AT)
    assert states.states == {"failed": 1, "invalid": 1, "never_run": 1, "success": 2}


def test_the_first_read_computes_and_the_next_answers_from_the_cache() -> None:
    async def scenario() -> None:
        calls: list[int] = []

        async def compute() -> ProblemsDigest:
            calls.append(1)
            return _digest(len(calls))

        cache = DigestCache(compute, max_age=3600)
        first, second = await cache.read(), await cache.read()
        assert first.broken_refs.count == second.broken_refs.count == 1
        assert len(calls) == 1

    asyncio.run(scenario())


def test_a_stale_digest_is_answered_at_once_while_one_refresh_runs_in_the_background() -> None:
    async def scenario() -> None:
        release = asyncio.Event()
        calls: list[int] = []

        async def compute() -> ProblemsDigest:
            calls.append(1)
            if len(calls) > 1:
                await release.wait()  # the refresh is slow: a read must not wait on it
            return _digest(len(calls))

        cache = DigestCache(compute, max_age=0)
        assert (await cache.read()).broken_refs.count == 1
        # Several reads while the refresh is in flight all get the old digest and start no second refresh.
        answers = [(await cache.read()).broken_refs.count for _ in range(3)]
        assert answers == [1, 1, 1]
        await asyncio.sleep(0)
        assert len(calls) == 2
        release.set()
        await asyncio.sleep(0.01)
        assert (await cache.read()).broken_refs.count == 2

    asyncio.run(scenario())


def test_a_refresh_that_fails_keeps_answering_the_last_digest_and_a_first_one_that_fails_raises() -> None:
    async def scenario() -> None:
        outcomes: list[ProblemsDigest | Exception] = [RuntimeError("no first digest"), _digest(1), RuntimeError("doctor broke")]

        async def compute() -> ProblemsDigest:
            outcome = outcomes.pop(0)
            if isinstance(outcome, Exception):
                raise outcome
            return outcome

        cache = DigestCache(compute, max_age=0)
        try:
            await cache.read()
        except RuntimeError as exc:
            assert str(exc) == "no first digest"
        else:
            message = "the first failure must reach the caller"
            raise AssertionError(message)
        assert (await cache.read()).broken_refs.count == 1
        assert (await cache.read()).broken_refs.count == 1  # starts the failing refresh
        await asyncio.sleep(0.01)
        assert (await cache.read()).broken_refs.count == 1

    asyncio.run(scenario())
