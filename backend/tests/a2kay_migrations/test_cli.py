"""`a2kay migrate`'s safety around the format change (cli.py): the tag before it, and what refuses to start it."""

from __future__ import annotations

import os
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
    _ = git.run_git(vault, "init", "-q", "-b", "main", ambient=os.environ)
    _ = (vault / "note.md").write_text("x\n", encoding="utf-8")
    _ = git.run_git(vault, "add", "-A", ambient=os.environ)
    _ = git.run_git(vault, "commit", "-qm", "first", env=_AUTHOR, ambient=os.environ)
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
    assert git.run_git(vault, "tag", "--list", ambient=os.environ).split() == ["a2kay/pre-migrate-format-none-20261028T090000Z"]


def test_a_same_named_tag_on_another_commit_is_still_an_error(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    vault = _repo(tmp_path)
    monkeypatch.setattr(cli, "datetime", _FrozenClock)
    _ = git.run_git(vault, "tag", "a2kay/pre-migrate-format-none-20261028T090000Z", ambient=os.environ)
    _ = (vault / "note.md").write_text("y\n", encoding="utf-8")
    _ = git.run_git(vault, "commit", "-qam", "second", env=_AUTHOR, ambient=os.environ)
    with pytest.raises(SystemExit, match="could not tag"):
        cli._tag_before_format_change(vault, None, allow_dirty=False, say=lambda _s: None)


def test_a_vault_whose_state_cannot_be_read_stops_cleanly_and_writes_nothing(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    vault = _repo(tmp_path)

    def broken(_vault: Path, **_kw: object) -> list[str]:
        msg = "git is not installed"
        raise git.GitError(msg, retryable=False)

    monkeypatch.setattr(git, "dirty_rels", broken)
    with pytest.raises(SystemExit, match="is git installed"):
        cli._tag_before_format_change(vault, None, allow_dirty=False, say=lambda _s: None)
    assert git.run_git(vault, "tag", "--list", ambient=os.environ) == ""


@pytest.mark.parametrize(("owner_job", "record_left"), [(False, False), (True, True)])
def test_the_trust_record_goes_with_the_last_job_file_and_stays_while_the_owner_keeps_one(
    tmp_path: Path, owner_job: bool, record_left: bool
) -> None:
    from a2kay.core.vault.layout import VaultLayout  # noqa: PLC0415 — one test's need
    from a2kay.services.jobs.trust import TrustStore  # noqa: PLC0415

    layout = VaultLayout.resolve("trust-clear", tmp_path / "vault", tmp_path / "config")
    layout.jobs_dir.mkdir(parents=True)
    (layout.jobs_dir / "mine.py").write_text("# the owner's own job\n", encoding="utf-8")
    store = TrustStore(layout.trust_path)
    store.grant(layout.vault_root, layout.jobs_dir)
    if not owner_job:
        (layout.jobs_dir / "mine.py").unlink()

    cli._clear_trust_of_an_empty_jobs_folder(layout)

    assert store.revoke(layout.vault_root) is record_left
