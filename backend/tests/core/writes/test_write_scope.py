from __future__ import annotations

import asyncio

import pytest

from a2kay.core.calls.call_context import Call, entered
from a2kay.core.writes.write_scope import Change, WriteScope

ROBIN = "kay://entity/note/robin"


class _Recorder:
    def __init__(self, *, fail: bool = False) -> None:
        self.changes: list[Change] = []
        self.fail = fail

    def record(self, change: Change) -> str | None:
        self.changes.append(change)
        if self.fail:
            msg = "git exploded"
            raise RuntimeError(msg)
        return "sha"


def _scope() -> tuple[WriteScope, _Recorder]:
    recorder = _Recorder()
    return WriteScope(history=recorder), recorder


def test_one_scope_is_one_change_of_exactly_the_touched_paths() -> None:
    scope, recorder = _scope()

    async def write() -> None:
        async with scope():
            WriteScope.touched("Notes/robin.md", entity=ROBIN)
            WriteScope.touched("Notes/robin.md", "Notes/_index.md")

    asyncio.run(write())

    assert len(recorder.changes) == 1
    assert recorder.changes[0].paths == ("Notes/robin.md", "Notes/_index.md")
    assert ("A2kay-Entity", ROBIN) in recorder.changes[0].trailers


def test_a_nested_scope_commits_once_on_the_outer_exit() -> None:
    scope, recorder = _scope()

    async def write() -> None:
        async with scope():
            WriteScope.touched("a.md")
            async with scope():
                WriteScope.touched("b.md")
            assert recorder.changes == []

    asyncio.run(write())

    assert [c.paths for c in recorder.changes] == [("a.md", "b.md")]


def test_the_scope_commits_what_landed_even_when_the_body_raised() -> None:
    scope, recorder = _scope()

    async def write() -> None:
        async with scope():
            WriteScope.touched("a.md")
            msg = "entry 2 failed"
            raise ValueError(msg)

    with pytest.raises(ValueError, match="entry 2"):
        asyncio.run(write())

    assert [c.paths for c in recorder.changes] == [("a.md",)]


def test_a_scope_that_touched_nothing_records_nothing() -> None:
    scope, recorder = _scope()

    async def write() -> None:
        async with scope():
            pass

    asyncio.run(write())
    assert recorder.changes == []


def test_touching_outside_any_scope_is_a_no_op() -> None:
    WriteScope.touched("a.md")
    WriteScope.moved("a.md", "b.md")


@pytest.mark.parametrize("paid", [None, False, True])
@pytest.mark.parametrize("setting", [None, "off", "records"])
def test_the_change_names_the_verb_call_that_made_it(monkeypatch: pytest.MonkeyPatch, paid: bool | None, setting: str | None) -> None:
    if setting is None:
        monkeypatch.delenv("A2KAY_SYNC_MERGE", raising=False)
    else:
        monkeypatch.setenv("A2KAY_SYNC_MERGE", setting)
    scope, recorder = _scope()
    call = Call(principal="job:adopt_inbox", verb="entity.create", job_run="run-7", job_paid=paid)

    async def write() -> None:
        with entered(call):
            async with scope():
                WriteScope.touched("Notes/robin.md", entity=ROBIN)

    asyncio.run(write())

    change = recorder.changes[0]
    assert change.label == "entity.create note/robin"
    assert change.principal == "job:adopt_inbox"
    assert ("A2kay-Principal", "job:adopt_inbox") in change.trailers
    assert ("A2kay-Trace", call.trace_id) in change.trailers
    assert ("A2kay-Job-Run", "run-7") in change.trailers
    if setting == "records":
        assert ("A2kay-Job-Paid", "no" if paid is False else "yes") in change.trailers
    else:
        assert all(key != "A2kay-Job-Paid" for key, _ in change.trailers)


def test_a_move_stages_both_paths_and_records_the_relocation() -> None:
    scope, recorder = _scope()

    async def write() -> None:
        async with scope():
            WriteScope.moved("Notes/robin.md", "Archive/robin.md", entity=ROBIN)

    asyncio.run(write())

    change = recorder.changes[0]
    assert change.paths == ("Notes/robin.md", "Archive/robin.md")
    assert ("A2kay-Path", "Notes/robin.md -> Archive/robin.md") in change.trailers


def test_a_batch_is_one_commit_under_its_label() -> None:
    scope, recorder = _scope()

    async def migrate() -> None:
        async with scope.batch("migration: strip ids"):
            for n in range(3):
                async with scope():
                    WriteScope.touched(f"Projects/{n}.md")

    asyncio.run(migrate())

    assert len(recorder.changes) == 1
    assert recorder.changes[0].label == "migration: strip ids"
    assert len(recorder.changes[0].paths) == 3


def test_a_scope_with_no_call_is_attributed_to_its_own_principal() -> None:
    scope, recorder = _scope()

    async def watcher() -> None:
        async with scope(label="external edit", principal="fs"):
            WriteScope.touched("Notes/robin.md")

    asyncio.run(watcher())

    assert recorder.changes[0].principal == "fs"
    assert recorder.changes[0].label == "external edit"


def test_a_failing_recorder_never_fails_the_write() -> None:
    recorder = _Recorder(fail=True)
    scope = WriteScope(history=recorder)

    async def write() -> str:
        async with scope():
            WriteScope.touched("a.md")
        return "written"

    assert asyncio.run(write()) == "written"
    assert len(recorder.changes) == 1


def test_scopes_in_two_tasks_serialize_and_commit_separately() -> None:
    scope, recorder = _scope()
    order: list[str] = []

    async def writer(name: str) -> None:
        async with scope():
            order.append(f"{name}-in")
            await asyncio.sleep(0.01)
            WriteScope.touched(f"{name}.md")
            order.append(f"{name}-out")

    async def both() -> None:
        await asyncio.gather(writer("a"), writer("b"))

    asyncio.run(both())

    assert order in (["a-in", "a-out", "b-in", "b-out"], ["b-in", "b-out", "a-in", "a-out"])
    assert sorted(c.paths for c in recorder.changes) == [("a.md",), ("b.md",)]


def test_the_change_names_the_session_that_made_it() -> None:
    scope, recorder = _scope()
    call = Call(principal="mcp:claude-code", verb="entity.update", session_id="a1b2c3")

    async def write() -> None:
        with entered(call):
            async with scope():
                WriteScope.touched("Notes/robin.md", entity=ROBIN)

    asyncio.run(write())

    assert ("A2kay-Session", "a1b2c3") in recorder.changes[0].trailers
