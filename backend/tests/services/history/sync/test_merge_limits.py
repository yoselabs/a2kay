from __future__ import annotations

import json
from typing import TYPE_CHECKING

import git_porcelain as git
import pytest
from git_porcelain.testing import git as command

from a2kay.services.history.sync import adapter, limits
from tests.services.history.sync.test_adapter import BASE, pending, write

if TYPE_CHECKING:
    from collections.abc import Mapping
    from pathlib import Path

    from git_porcelain.real import Done


@pytest.mark.parametrize("operation", ["merge-tree", "merge-base", "diff-tree", "ls-tree"])
def test_record_merge_git_timeout_is_reported_before_publication(
    clones: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch, operation: str
) -> None:
    late, remote = clones
    write(late, {"Notes/1.md": BASE.replace(b"Plan", b"Late plan")})
    write(remote, {"Notes/1.md": BASE.replace(b"Harbor", b"Pier")})
    command(remote, "push", "-q")
    command(late, "fetch", "-q")
    before = command(late, "rev-parse", "HEAD").strip()
    original = (late / "Notes/1.md").read_bytes()
    real = git.RealRepo.try_run

    def invoke(
        _self: git.RealRepo,
        cwd: Path,
        *args: str,
        pin: bool = True,
        stdin: str | None = None,
        env: Mapping[str, str] | None = None,
        timeout: float | None = None,
    ) -> Done:
        if operation in args:
            timeout = timeout or _self.read_timeout
            assert timeout is not None
            assert 0 < timeout <= 60
            msg = f"git {operation} timed out after 60s"
            raise git.GitTimeout(msg)
        return real(_self, cwd, *args, pin=pin, stdin=stdin, env=env, timeout=timeout)

    with monkeypatch.context() as patch:
        patch.setattr(git.RealRepo, "try_run", invoke)
        result = adapter.merge(late, "origin/main")

    assert result.state == "blocked"
    assert result.error is not None
    assert f"git {operation} timed out" in result.error
    assert command(late, "rev-parse", "HEAD").strip() == before
    assert (late / "Notes/1.md").read_bytes() == original
    assert not command(late, "status", "--porcelain").strip()
    assert not (late / ".git/MERGE_HEAD").exists()
    assert not (late / ".git/index.lock").exists()


def test_record_merge_python_deadline_is_reported_before_publication(clones: tuple[Path, Path]) -> None:
    late, published = clones
    write(late, {"Notes/1.md": BASE.replace(b"Plan", b"Late plan")})
    write(published, {"Notes/1.md": BASE.replace(b"Harbor", b"Pier")})
    command(published, "push", "-q")
    command(late, "fetch", "-q")
    before = command(late, "rev-parse", "HEAD").strip()
    ticks = iter((0.0, limits.MERGE_SECONDS + 1))
    with limits.bounded(clock=lambda: next(ticks)):
        result = adapter.merge(late, "origin/main")
    assert result.state == "blocked"
    assert result.error is not None
    assert "record merge timed out" in result.error
    assert command(late, "rev-parse", "HEAD").strip() == before
    assert not command(late, "status", "--porcelain").strip()
    assert not (late / ".git/MERGE_HEAD").exists()


def test_merge_notices_references_when_218_records_are_retired_in_one_commit(clones: tuple[Path, Path]) -> None:
    late, published = clones
    retired = {f"Notes/{number}.md": BASE.replace(b"Harbor", f"Harbor {number}".encode()) for number in range(2, 220)}
    retired["Notes/4.md"] = retired["Notes/4.md"].replace(b"tags: []", b"aliases: [Berth]")
    write(late, dict(retired))
    command(late, "push", "-q")
    command(published, "pull", "-q")
    holders = {
        "Notes/300.md": BASE + b"[[note/0002#Plan|shown name]]\n",
        "Notes/301.md": BASE + b"[[Harbor 3]]\n",
        "Notes/302.md": BASE + b"[[Berth]]\n",
    }
    write(late, dict(holders))
    write(published, {**dict.fromkeys(retired), ".a2kay/retired-ids.json": b'{"note":219}\n'})
    command(published, "push", "-q")
    command(late, "fetch", "-q")

    result = adapter.merge(late, "origin/main")

    assert result.state == "merged", result.error
    assert all(not (late / path).exists() for path in retired)
    notices = [notice for waiting in pending(late) for notice in waiting.notices]
    assert all(any(notice.path == path and notice.content == content for notice in notices) for path, content in holders.items())
    assert json.loads((late / ".a2kay/retired-ids.json").read_bytes()) == {"note": 219}
