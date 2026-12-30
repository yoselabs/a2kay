from __future__ import annotations

import contextlib
import logging
import os
import time
from dataclasses import dataclass
from itertools import islice
from pathlib import Path
from typing import TYPE_CHECKING

import git_porcelain as git
from atomic_io import atomic_write_text

from a2kay.core.writes.read_only import read_only
from a2kay.services.history.write_lock import git_write_lock, remote_lock

if TYPE_CHECKING:
    from collections.abc import Callable, Generator, Iterator

log = logging.getLogger(__name__)

LOOSE_THRESHOLD = 1000
BATCH_SIZE = 1000
BATCH_TIMEOUT = 10.0
PASS_BUDGET = 30.0
_BATCH_SIZE_FILE = "a2kay-loose-batch-size"
_HEX = frozenset("0123456789abcdef")


def _names(folder: Path) -> Iterator[str]:
    try:
        with os.scandir(folder) as entries:
            for entry in entries:
                if len(entry.name) in {38, 62} and _HEX.issuperset(entry.name):
                    yield entry.name
    except FileNotFoundError:
        return


def loose_objects(objects: Path, limit: int) -> list[str]:
    found = (f"{prefix:02x}{name}" for prefix in range(256) for name in _names(objects / f"{prefix:02x}"))
    return list(islice(found, limit))


def above_threshold(objects: Path) -> bool:
    return len(loose_objects(objects, LOOSE_THRESHOLD + 1)) > LOOSE_THRESHOLD


@dataclass(frozen=True)
class _Pass:
    vault: Path
    git_dir: Path
    objects: Path
    merge_locked: Callable[[], bool]
    timeout: float


def pack_loose(vault: Path, *, merge_locked: Callable[[], bool], batch_timeout: float = BATCH_TIMEOUT) -> None:
    try:
        _pack_loose(vault, merge_locked, batch_timeout)
    except (git.GitError, OSError) as exc:
        log.warning("history: loose-object packing deferred: %s", " ".join(str(exc).splitlines()))


def _pack_loose(vault: Path, merge_locked: Callable[[], bool], timeout: float) -> None:
    found = git.git_dir(vault)
    if found is None or _blocked(found, merge_locked):
        return
    repo = git.RealRepo(vault, ambient=os.environ)
    where = Path(repo.run(vault, "rev-parse", "--git-path", "objects", timeout=timeout).out.strip())
    run = _Pass(vault, found, where if where.is_absolute() else vault / where, merge_locked, timeout)
    if not above_threshold(run.objects):
        return
    size = _batch_size(found / _BATCH_SIZE_FILE)
    deadline = time.monotonic() + PASS_BUDGET
    while time.monotonic() < deadline:
        more = _locked_batch(repo, run, size)
        if more is None:
            return
        if not more:
            break
        time.sleep(0.01)
    with _between_transfers(vault) as free:
        if free:
            repo.run(vault, "multi-pack-index", "write", "--no-progress", timeout=timeout)


@contextlib.contextmanager
def _between_transfers(vault: Path) -> Generator[bool]:
    lock = remote_lock(vault)
    free = lock.acquire(blocking=False)
    try:
        yield free
    finally:
        if free:
            lock.release()


def _locked_batch(repo: git.RealRepo, run: _Pass, size: int) -> bool | None:
    with _between_transfers(run.vault) as free:
        if not free:
            return None
        with git_write_lock(run.vault):
            if _blocked(run.git_dir, run.merge_locked):
                return None
            try:
                return _pack_batch(repo, run, size)
            except git.GitTimeout:
                atomic_write_text(run.git_dir / _BATCH_SIZE_FILE, f"{max(1, size // 2)}\n")
                raise


def _blocked(git_dir: Path, merge_locked: Callable[[], bool]) -> bool:
    return read_only() or merge_locked() or (git_dir / "record-merge-owner").exists()


def _batch_size(size_path: Path) -> int:
    try:
        recorded = size_path.read_text(encoding="utf-8").strip()
    except FileNotFoundError:
        return BATCH_SIZE
    return min(BATCH_SIZE, max(1, int(recorded))) if recorded.isdecimal() else BATCH_SIZE


def _pack_batch(repo: git.RealRepo, run: _Pass, size: int) -> bool:
    repo.run(run.vault, "prune-packed", "--quiet", timeout=run.timeout)
    names = loose_objects(run.objects, size)
    if not names:
        return False
    (run.objects / "pack").mkdir(exist_ok=True)
    listed = "".join(f"{name}\n" for name in names)
    repo.run(run.vault, "pack-objects", "--quiet", str(run.objects / "pack" / "loose"), stdin=listed, timeout=run.timeout)
    repo.run(run.vault, "prune-packed", "--quiet", timeout=run.timeout)
    return above_threshold(run.objects)
