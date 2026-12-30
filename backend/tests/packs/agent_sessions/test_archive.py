from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from any_objectstore import LocalStore, ObjectStore, Stored

from a2kay.packs.agent_sessions.archive import ArchiveAbortedError, run_archive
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

    assert (report.uploaded, report.failed) == (1, 1)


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
