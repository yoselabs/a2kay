from __future__ import annotations

import os
import shutil
import threading
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace
from typing import TYPE_CHECKING
from unittest.mock import Mock

import git_porcelain as git
import pytest
from git_porcelain.testing import git as command

from a2kay.services.history import maintenance
from a2kay.services.history.sync import MergeLock
from a2kay.services.history.write_lock import LOCK_NAME, git_write_lock, remote_lock

if TYPE_CHECKING:
    from collections.abc import Generator, Iterator
    from concurrent.futures import Future

    from git_porcelain.real import Done


@pytest.fixture
def loose_vault(tmp_path: Path, request: pytest.FixtureRequest) -> Path:
    vault = tmp_path / "vault"
    vault.mkdir()
    command(vault, "init", "-q")
    inputs = tmp_path / "inputs"
    inputs.mkdir()
    count = getattr(request, "param", 2400)
    paths = [inputs / str(i) for i in range(count)]
    for i, path in enumerate(paths):
        path.write_text(f"survey {i}\n", encoding="utf-8")
    git.run_git(vault, "hash-object", "-w", "--stdin-paths", stdin="".join(f"{p}\n" for p in paths), ambient=os.environ)
    return vault


@pytest.mark.parametrize("marker", ["MERGE_HEAD", "record-merge-owner"])
@pytest.mark.parametrize("setting", ["off", "records"])
def test_packing_skips_an_unfinished_merge(loose_vault: Path, monkeypatch: pytest.MonkeyPatch, marker: str, setting: str) -> None:
    monkeypatch.setenv("A2KAY_SYNC_MERGE", setting)
    (loose_vault / ".git" / marker).write_text("unresolved\n", encoding="utf-8")
    run = Mock(side_effect=AssertionError("must not start maintenance"))
    monkeypatch.setattr(git.RealRepo, "run", run)

    maintenance.pack_loose(loose_vault, merge_locked=MergeLock(loose_vault).locked)

    run.assert_not_called()


@pytest.mark.parametrize("marker", ["MERGE_HEAD", "record-merge-owner"])
def test_packing_rechecks_merge_safety_between_batches(loose_vault: Path, monkeypatch: pytest.MonkeyPatch, marker: str) -> None:
    real_run = git.RealRepo.run
    batches: list[bool] = []

    def run(self: git.RealRepo, cwd: Path, *args: str, stdin: str | None = None, timeout: float | None = None) -> Done:
        result = real_run(self, cwd, *args, stdin=stdin, timeout=timeout)
        if "pack-objects" in args:
            batches.append(True)
            (loose_vault / ".git" / marker).write_text("unresolved\n", encoding="utf-8")
        return result

    monkeypatch.setattr(git.RealRepo, "run", run)
    maintenance.pack_loose(loose_vault, merge_locked=MergeLock(loose_vault).locked)
    assert len(batches) == 1


def test_packing_waits_for_the_write_lock_and_releases_it_between_batches(loose_vault: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    entered = threading.Event()
    writer_started = threading.Event()
    writer_finished = threading.Event()
    batches: list[bool] = []
    writes: list[Future[None]] = []
    real_run = git.RealRepo.run

    def run(self: git.RealRepo, cwd: Path, *args: str, stdin: str | None = None, timeout: float | None = None) -> Done:
        if "pack-objects" in args:
            entered.set()
            if not batches:
                writes.append(writer.submit(write))
                assert writer_started.wait(30)
            else:
                assert writer_finished.wait(30)
            batches.append(True)
        return real_run(self, cwd, *args, stdin=stdin, timeout=timeout)

    def write() -> None:
        writer_started.set()
        with git_write_lock(loose_vault, timeout=30):
            writer_finished.set()

    monkeypatch.setattr(git.RealRepo, "run", run)
    lock = MergeLock(loose_vault)
    with ThreadPoolExecutor(max_workers=1) as pool, ThreadPoolExecutor(max_workers=1) as writer:
        with git_write_lock(loose_vault):
            future = pool.submit(maintenance.pack_loose, loose_vault, merge_locked=lock.locked)
            assert not entered.wait(0.05)
        future.result(timeout=30)
        with git_write_lock(loose_vault, timeout=0.1):
            pass
    assert entered.is_set()
    assert len(batches) > 1
    assert writer_finished.is_set()
    for write_future in writes:
        write_future.result()


@pytest.mark.parametrize(("loose_vault", "expected"), [(1000, False), (1001, True)], indirect=["loose_vault"])
def test_packing_only_starts_above_the_loose_object_threshold(loose_vault: Path, expected: bool) -> None:
    maintenance.pack_loose(loose_vault, merge_locked=MergeLock(loose_vault).locked)
    stats = dict(line.split(": ", 1) for line in command(loose_vault, "count-objects", "-v").splitlines())
    assert (int(stats["in-pack"]) > 0) is expected


def test_the_threshold_probe_stops_at_1001_names_without_stat_or_object_reads(monkeypatch: pytest.MonkeyPatch) -> None:
    visited: list[int] = []

    def names() -> Iterator[SimpleNamespace]:
        for i in range(100_000):
            visited.append(i)
            yield SimpleNamespace(name=f"{i:038x}")

    @contextmanager
    def scan(_path: Path) -> Generator[Iterator[SimpleNamespace]]:
        yield names()

    monkeypatch.setattr(os, "scandir", scan)
    assert maintenance.above_threshold(Path("unused"))
    assert len(visited) == 1001


@pytest.mark.parametrize("failure", [git.GitError("pack failed"), git.GitTimeout("pack timed out")])
def test_failed_packing_logs_once_and_the_next_pass_can_progress(
    loose_vault: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture, failure: git.GitError
) -> None:
    real_run = git.RealRepo.run
    failed = False
    sizes: list[int] = []

    def run(self: git.RealRepo, cwd: Path, *args: str, stdin: str | None = None, timeout: float | None = None) -> Done:
        nonlocal failed
        if "pack-objects" in args:
            sizes.append(len((stdin or "").splitlines()))
            if not failed:
                failed = True
                raise failure
        return real_run(self, cwd, *args, stdin=stdin, timeout=timeout)

    monkeypatch.setattr(git.RealRepo, "run", run)
    lock = MergeLock(loose_vault)
    maintenance.pack_loose(loose_vault, merge_locked=lock.locked)
    assert len(caplog.records) == 1
    with git_write_lock(loose_vault, timeout=0.1):
        pass
    maintenance.pack_loose(loose_vault, merge_locked=lock.locked)
    assert int(dict(line.split(": ", 1) for line in command(loose_vault, "count-objects", "-v").splitlines())["in-pack"]) > 0
    if isinstance(failure, git.GitTimeout):
        assert sizes[1] < sizes[0]


def test_a_timed_out_git_child_leaves_no_lock_and_the_next_sync_can_pack(
    loose_vault: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    executable = shutil.which("git")
    assert executable is not None
    helpers = tmp_path / "git-helpers"
    helpers.mkdir()
    started = tmp_path / "pack-started"
    wrapper = helpers / "git"
    wrapper.write_text(
        f'#!/bin/sh\nfor arg do\n if [ "$arg" = pack-objects ] && [ ! -e "{started}" ]; then\n'
        f'  : > "{started}"\n  exec sleep 30\n fi\ndone\nexec "{executable}" "$@"\n',
        encoding="utf-8",
    )
    wrapper.chmod(0o755)
    monkeypatch.setenv("PATH", f"{helpers}{os.pathsep}{os.environ['PATH']}")
    lock = MergeLock(loose_vault)

    maintenance.pack_loose(loose_vault, merge_locked=lock.locked, batch_timeout=1.0)

    assert started.exists()
    assert len(caplog.records) == 1
    assert not [p for p in (loose_vault / ".git").rglob("*.lock") if p.name != LOCK_NAME]
    with git_write_lock(loose_vault, timeout=0.1):
        pass
    maintenance.pack_loose(loose_vault, merge_locked=lock.locked)
    stats = dict(line.split(": ", 1) for line in command(loose_vault, "count-objects", "-v").splitlines())
    assert int(stats["in-pack"]) > 0
    assert int(stats["count"]) < 2400
    command(loose_vault, "fsck", "--full", "--no-reflogs")


def test_packing_never_runs_beside_a_transfer(loose_vault: Path) -> None:
    objects = loose_vault / ".git" / "objects"
    before = maintenance.loose_objects(objects, 10_000)
    lock = MergeLock(loose_vault)
    with remote_lock(loose_vault):
        maintenance.pack_loose(loose_vault, merge_locked=lock.locked)
    assert maintenance.loose_objects(objects, 10_000) == before

    maintenance.pack_loose(loose_vault, merge_locked=lock.locked)

    assert not maintenance.above_threshold(objects)
