"""`a2kay migrate`'s safety around the format change (cli.py): the tag before it, and what refuses to start it."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING, override

import git_porcelain as git
import pytest

from a2kay_migrations import cli

if TYPE_CHECKING:
    from pathlib import Path

_AUTHOR = {
    "GIT_AUTHOR_NAME": "Robin",
    "GIT_AUTHOR_EMAIL": "robin@example.test",
    "GIT_COMMITTER_NAME": "Robin",
    "GIT_COMMITTER_EMAIL": "robin@example.test",
}


def _repo(tmp_path: Path) -> Path:
    vault = tmp_path / "vault"
    vault.mkdir()
    _ = git.run_git(vault, "init", "-q", "-b", "main")
    _ = (vault / "note.md").write_text("x\n", encoding="utf-8")
    _ = git.run_git(vault, "add", "-A")
    _ = git.run_git(vault, "commit", "-qm", "first", env=_AUTHOR)
    return vault


class _FrozenClock(datetime):
    @classmethod
    @override
    def now(cls, tz=None):
        return cls(2026, 10, 28, 9, 0, 0, tzinfo=tz or UTC)


def test_a_retry_within_the_same_second_finds_its_own_tag_and_succeeds(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    vault = _repo(tmp_path)
    monkeypatch.setattr(cli, "datetime", _FrozenClock)
    said: list[str] = []

    cli._tag_before_format_change(vault, None, allow_dirty=False, say=said.append)
    cli._tag_before_format_change(vault, None, allow_dirty=False, say=said.append)

    assert said[0].startswith("tagged the vault's state before migrating: a2kay/pre-migrate-format-none-20261028T090000Z")
    assert said[1] == "the vault's state is already tagged: a2kay/pre-migrate-format-none-20261028T090000Z"
    assert git.run_git(vault, "tag", "--list").split() == ["a2kay/pre-migrate-format-none-20261028T090000Z"]


def test_a_same_named_tag_on_another_commit_is_still_an_error(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    vault = _repo(tmp_path)
    monkeypatch.setattr(cli, "datetime", _FrozenClock)
    _ = git.run_git(vault, "tag", "a2kay/pre-migrate-format-none-20261028T090000Z")
    _ = (vault / "note.md").write_text("y\n", encoding="utf-8")
    _ = git.run_git(vault, "commit", "-qam", "second", env=_AUTHOR)
    with pytest.raises(SystemExit, match="could not tag"):
        cli._tag_before_format_change(vault, None, allow_dirty=False, say=lambda _s: None)


def test_a_vault_whose_state_cannot_be_read_stops_cleanly_and_writes_nothing(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    vault = _repo(tmp_path)

    def broken(_vault: Path) -> list[str]:
        msg = "git is not installed"
        raise git.GitError(msg, retryable=False)

    monkeypatch.setattr(git, "dirty_rels", broken)
    with pytest.raises(SystemExit, match="is git installed"):
        cli._tag_before_format_change(vault, None, allow_dirty=False, say=lambda _s: None)
    assert git.run_git(vault, "tag", "--list") == ""
