from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from any_objectstore import LocalStore, ObjectStore, Stored
from any_work import Failure, Fixed, Item, Kind, State, Work

from a2kay.packs.agent_sessions.archive import ArchiveAbortedError, ArchiveRuntime, archive_key, run_archive
from a2kay.packs.agent_sessions.discover import discover_sessions
from tests.packs.agent_sessions._tree import write_session

if TYPE_CHECKING:
    from pathlib import Path

    from a2kay.packs.agent_sessions.archive import Report


def _run(home: Path, store: ObjectStore, state: Path, *, batch: int = 200) -> Report:
    sessions = discover_sessions(claude_home=home, desktop_dir=None, seed_dir=None)
    return run_archive(sessions, store=store, state_dir=state, batch=batch)


def _objects(store: ObjectStore) -> list[str]:
    return [o.key for o in store.list("snapshots/")]


def test_an_aborted_archive_preserves_every_failure_type(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    home, store, state = tmp_path / "h", LocalStore(tmp_path / "store"), tmp_path / "state"
    for index in range(5):
        write_session(home, str(index))
    errors = [PermissionError("private file"), *[ConnectionRefusedError("private endpoint") for _ in range(4)]]
    remaining = iter(errors)

    def put(*_args: object, **_kwargs: object) -> Stored:
        raise next(remaining)

    monkeypatch.setattr(store, "put", put)
    with pytest.raises(ArchiveAbortedError) as caught:
        _run(home, store, state)
    assert list(caught.value.exceptions) == errors


def test_a_second_run_uploads_nothing(tmp_path: Path) -> None:
    home, store, state = tmp_path / "h", LocalStore(tmp_path / "store"), tmp_path / "state"
    for sid in ("a", "b", "c"):
        write_session(home, sid)

    first = _run(home, store, state)
    second = _run(home, store, state)

    assert (first.uploaded, second.uploaded, second.built) == (3, 0, 0)
    assert len(_objects(store)) == 3


def test_a_grown_session_adds_one_object_and_keeps_the_old(tmp_path: Path) -> None:
    home, store, state = tmp_path / "h", LocalStore(tmp_path / "store"), tmp_path / "state"
    path = write_session(home, "a")
    write_session(home, "b")
    _run(home, store, state)
    before = set(_objects(store))
    with path.open("a", encoding="utf-8") as fh:
        fh.write('{"type":"user","n":9}\n')

    report = _run(home, store, state)

    assert report.uploaded == 1
    assert before < set(_objects(store))
    assert len(_objects(store)) == len(before) + 1


def test_a_batch_takes_the_newest_first_and_the_next_run_the_rest(tmp_path: Path) -> None:
    home, store, state = tmp_path / "h", LocalStore(tmp_path / "store"), tmp_path / "state"
    write_session(home, "old", mtime=1_000)
    write_session(home, "new", mtime=3_000)
    write_session(home, "mid", mtime=2_000)

    first = _run(home, store, state, batch=2)
    second = _run(home, store, state, batch=2)

    assert (first.uploaded, first.remaining) == (2, 1)
    assert (second.uploaded, second.remaining) == (1, 0)


class _DiesOnNthPut(LocalStore):
    def __init__(self, root: Path, die_on: int) -> None:
        super().__init__(root)
        self.puts = 0
        self.die_on = die_on

    def put(self, key: str, source, *, sha256: str | None = None) -> Stored:  # type: ignore[no-untyped-def, override]
        self.puts += key.startswith("snapshots/")
        if key.startswith("snapshots/") and self.puts == self.die_on:
            raise KeyboardInterrupt
        return super().put(key, source, sha256=sha256)


def test_a_killed_run_resumes_without_redoing_what_it_finished(tmp_path: Path) -> None:
    home, state = tmp_path / "h", tmp_path / "state"
    for i, sid in enumerate(("a", "b", "c", "d")):
        write_session(home, sid, mtime=1_000 + i)

    with pytest.raises(KeyboardInterrupt):
        _run(home, _DiesOnNthPut(tmp_path / "store", die_on=3), state)
    store = LocalStore(tmp_path / "store")
    assert len(_objects(store)) == 2

    report = _run(home, store, state)

    assert report.uploaded == 2
    assert len(_objects(store)) == 4


def test_a_source_that_vanished_is_one_failure_not_a_dead_run(tmp_path: Path) -> None:
    home, store, state = tmp_path / "h", LocalStore(tmp_path / "store"), tmp_path / "state"
    write_session(home, "a")
    gone = write_session(home, "b")
    sessions = discover_sessions(claude_home=home, desktop_dir=None, seed_dir=None)
    gone.unlink()

    report = run_archive(sessions, store=store, state_dir=state, batch=200)

    assert (report.uploaded, report.retrying) == (1, 1)


def test_the_run_never_changes_a_source(tmp_path: Path) -> None:
    home, store, state = tmp_path / "h", LocalStore(tmp_path / "store"), tmp_path / "state"
    path = write_session(home, "a")
    before = (path.read_bytes(), path.stat().st_mtime_ns)

    _run(home, store, state)

    assert (path.read_bytes(), path.stat().st_mtime_ns) == before


def test_each_snapshot_gets_a_marker_naming_it_under_its_session(tmp_path: Path) -> None:
    from a2kay.packs.agent_sessions.markers import latest_marker  # noqa: PLC0415

    home, store, state = tmp_path / "h", LocalStore(tmp_path / "store"), tmp_path / "state"
    path = write_session(home, "a")
    _run(home, store, state)
    (first,) = _objects(store)
    with path.open("a", encoding="utf-8") as fh:
        fh.write('{"type":"user","n":9}\n')
    _run(home, store, state)

    latest = latest_marker(store, "a")

    assert latest is not None
    assert f"snapshots/{latest.snapshot}.tar.zst" in _objects(store)
    assert f"snapshots/{latest.snapshot}.tar.zst" != first
    assert latest_marker(store, "no-such-session") is None


def test_remaining_counts_only_the_archives_own_rows(tmp_path: Path) -> None:
    from any_work import Item, Work  # noqa: PLC0415

    home, store, state = tmp_path / "h", LocalStore(tmp_path / "store"), tmp_path / "state"
    for sid in ("a", "b", "c"):
        write_session(home, sid)
    state.mkdir()
    Work(state / "work.db", state / "leases").enqueue([Item("import:x@1", kind="conversation", payload={})])

    report = _run(home, store, state, batch=1)

    assert report.remaining == 2


def test_missing_sessions_wait_without_attempts_or_starving_readable_sessions(tmp_path: Path) -> None:
    home, state = tmp_path / "h", tmp_path / "state"
    store = LocalStore(tmp_path / "store")
    write_session(home, "missing", mtime=3000)
    sessions = discover_sessions(claude_home=home, desktop_dir=None, seed_dir=None)
    run_archive(sessions, store=store, state_dir=state, batch=0)
    write_session(home, "readable", mtime=1000)
    readable = [s for s in discover_sessions(claude_home=home, desktop_dir=None, seed_dir=None) if s.id == "readable"]
    for _ in range(2):
        report = run_archive(readable, store=store, state_dir=state, batch=1, runtime=ArchiveRuntime(unavailable_machines={"missing"}))
        assert report.remaining == 1
    work = Work(state / "work.db", state / "leases")
    row = work.state(archive_key(sessions[0]))
    assert row is not None
    assert (row.state, row.attempts) == (State.PENDING, 0)
    work.close()
    assert _run(home, store, state).uploaded == 1


def test_five_failures_retry_daily_and_stay_blocked_until_success(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    home, state = tmp_path / "h", tmp_path / "state"
    store = LocalStore(tmp_path / "store")
    write_session(home, "a")
    now = [10000.0]

    def refuse(*_args: object, **_kwargs: object) -> Stored:
        message = "fictional store unavailable"
        raise PermissionError(message)

    runtime = ArchiveRuntime(clock=lambda: now[0])
    sessions = discover_sessions(claude_home=home, desktop_dir=None, seed_dir=None)
    put = store.put
    monkeypatch.setattr(store, "put", refuse)
    for attempt in range(1, 8):
        report = run_archive(sessions, store=store, state_dir=state, batch=200, runtime=runtime)
        assert report.retrying == 1
        assert report.blocked == int(attempt >= 5)
        assert not hasattr(report, "failed")
        if attempt >= 5:
            now[0] += 86399
            idle = run_archive(sessions, store=store, state_dir=state, batch=200, runtime=runtime)
            assert (idle.retrying, idle.blocked, idle.built) == (0, 1, 0)
            now[0] += 1
        else:
            now[0] += 86400
    monkeypatch.setattr(store, "put", put)
    report = run_archive(sessions, store=store, state_dir=state, batch=200, runtime=runtime)
    assert (report.uploaded, report.blocked, report.remaining) == (1, 0, 0)


@pytest.mark.parametrize("newer_mtime", [1000, 2000])
def test_recovery_is_idempotent_and_preserves_done_and_superseded_states(tmp_path: Path, newer_mtime: int) -> None:
    home, state = tmp_path / "h", tmp_path / "state"
    store = LocalStore(tmp_path / "store")
    for sid in ("retired", "quarantined", "done", "superseded", "other-permanent"):
        write_session(home, sid, mtime=1000)
    sessions = discover_sessions(claude_home=home, desktop_dir=None, seed_dir=None)
    state.mkdir()
    work = Work(state / "work.db", state / "leases", clock=lambda: 0)
    for session in sessions:
        key = archive_key(session)
        if session.id in {"retired", "quarantined"}:
            work.enqueue([Item(f"{session.key}@older", kind="snapshot", priority=-1000)])
            work.record(f"{session.key}@older", None)
        work.enqueue([Item(key, kind="snapshot", priority=-1000)])
        if session.id == "done":
            work.record(key, None)
        elif session.id == "quarantined":
            for _ in range(5):
                work.record(key, Failure(Kind.TRANSIENT, "fictional failure"))
        else:
            reason = "genuinely invalid" if session.id == "other-permanent" else "superseded or gone since it was queued"
            work.record(key, Failure(Kind.PERMANENT, reason))
        if session.id == "superseded":
            work.enqueue([Item(f"{session.key}@newer", kind="snapshot", priority=-newer_mtime)])
            work.record(f"{session.key}@newer", None)
    work.enqueue([Item("unrelated", kind="conversation")])
    work.record("unrelated", Failure(Kind.TRANSIENT, "fictional failure"))
    work.close()
    first_recovery = run_archive(sessions, store=store, state_dir=state, batch=0)
    second_recovery = run_archive(sessions, store=store, state_dir=state, batch=0)
    assert first_recovery.recovered == 2
    assert first_recovery.recovery_left == {"newer_version_archived": 1, "retired_for_another_cause": 1}
    assert second_recovery.recovered == 0
    assert second_recovery.recovery_left == first_recovery.recovery_left
    work = Work(state / "work.db", state / "leases")
    expected = {
        "retired": (State.PENDING, 1),
        "quarantined": (State.PENDING, 5),
        "done": (State.DONE, 1),
        "superseded": (State.PERMANENT, 1),
        "other-permanent": (State.PERMANENT, 1),
    }
    for session in sessions:
        row = work.state(archive_key(session))
        assert row is not None
        assert (row.state, row.attempts) == expected[session.id]
    work.close()
    first = run_archive(sessions, store=store, state_dir=state, batch=200)
    second = run_archive(sessions, store=store, state_dir=state, batch=200)
    assert first.uploaded == 2
    assert second.built == 0
    work = Work(state / "work.db", state / "leases")
    row = work.state("unrelated")
    assert row is not None
    assert row.attempts == 1
    work.close()


def test_stale_failed_states_are_not_blocked_and_dropped_rows_have_exclusive_reasons(tmp_path: Path) -> None:
    home, state = tmp_path / "h", tmp_path / "state"
    write_session(home, "current")
    state.mkdir()
    work = Work(state / "work.db", state / "leases", clock=lambda: 0, retry=Fixed(max_attempts=100, seconds=0))
    work.enqueue([Item("current@old", kind="snapshot"), Item("absent@old", kind="snapshot")])
    for _ in range(5):
        work.record("current@old", Failure(Kind.TRANSIENT, "fictional failure"))
    work.record("absent@old", Failure(Kind.PERMANENT, "superseded or gone since it was queued"))
    work.close()
    report = run_archive(
        discover_sessions(claude_home=home, desktop_dir=None, seed_dir=None),
        store=LocalStore(tmp_path / "store"),
        state_dir=state,
        batch=0,
    )
    assert report.blocked == 0
    assert report.recovered == 0
    assert report.recovery_left == {"not_current_on_disk": 1}
    report = run_archive(
        discover_sessions(claude_home=home, desktop_dir=None, seed_dir=None),
        store=LocalStore(tmp_path / "store"),
        state_dir=state,
        batch=2,
    )
    assert report.recovery_left == {"not_current_on_disk": 1, "newer_version_archived": 1}
