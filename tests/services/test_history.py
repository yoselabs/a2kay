"""History: the git adapter behind every write (server-owned-history D2, D5, D6, D8).

Real repos under ``tmp_path``; no subprocess mocking. The vault is a git work tree the
server owns; these tests drive :class:`GitHistory` directly with the :class:`Change` a write
scope would hand it.
"""

from __future__ import annotations

import subprocess
from typing import TYPE_CHECKING

import pytest

from a2kay.core.write_scope import Change
from a2kay.services.history import GitHistory, NullHistory, git_dir, is_repo, refused

if TYPE_CHECKING:
    from pathlib import Path


def _git(cwd: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(cwd), *args], check=True, capture_output=True, text=True).stdout


def _vault(tmp_path: Path) -> Path:
    vault = tmp_path / "vault"
    vault.mkdir()
    _git(vault, "init", "-q", "-b", "main")
    (vault / "seed.md").write_text("seed\n", encoding="utf-8")
    _git(vault, "add", "-A")
    _git(vault, "-c", "user.name=S", "-c", "user.email=s@example.com", "commit", "-qm", "seed")
    return vault


def _change(*paths: str, label: str = "entity.update note/robin", principal: str = "mcp:claude-code") -> Change:
    return Change(
        paths=paths,
        label=label,
        principal=principal,
        trailers=(("A2kay-Entity", "kay://entity/note/robin"), ("A2kay-Trace", "t-1")),
    )


def _files(vault: Path, sha: str) -> list[str]:
    return sorted(_git(vault, "show", "--name-only", "--format=", sha).split())


def test_record_commits_exactly_the_changed_paths(tmp_path: Path) -> None:
    vault = _vault(tmp_path)
    (vault / "Notes").mkdir()
    (vault / "Notes" / "robin.md").write_text("---\ntitle: Robin Vale\n---\n", encoding="utf-8")
    (vault / "scratch.txt").write_text("unrelated\n", encoding="utf-8")

    sha = GitHistory(vault).record(_change("Notes/robin.md"))

    assert sha is not None
    assert _files(vault, sha) == ["Notes/robin.md"]
    assert "scratch.txt" in _git(vault, "status", "--porcelain")


def test_record_skips_an_empty_commit(tmp_path: Path) -> None:
    vault = _vault(tmp_path)
    history = GitHistory(vault)
    assert history.record(_change("seed.md")) is None
    assert history.record(_change()) is None


def test_record_writes_subject_trailers_author_and_committer(tmp_path: Path) -> None:
    vault = _vault(tmp_path)
    (vault / "a.md").write_text("a\n", encoding="utf-8")

    sha = GitHistory(vault).record(_change("a.md"))

    assert sha is not None
    head = _git(vault, "show", "-s", "--format=%s|%an|%cn", sha).strip()
    assert head == "entity.update note/robin|mcp:claude-code|a2kay"
    trailers = _git(vault, "show", "-s", "--format=%(trailers:only,unfold)", sha)
    assert "A2kay-Entity: kay://entity/note/robin" in trailers
    assert "A2kay-Principal: mcp:claude-code" in trailers
    assert "A2kay-Trace: t-1" in trailers


def test_record_commits_with_no_git_identity_configured(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    monkeypatch.delenv("GIT_CONFIG_COUNT")  # the suite's identity is not a2kay's
    vault = _vault(tmp_path)
    (vault / "a.md").write_text("a\n", encoding="utf-8")
    assert GitHistory(vault).record(_change("a.md")) is not None


def test_record_ignores_a_failing_pre_commit_hook(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("GIT_CONFIG_COUNT")  # the suite turns hooks off; this one must run
    vault = _vault(tmp_path)
    hook = vault / ".git" / "hooks" / "pre-commit"
    hook.write_text("#!/bin/sh\nexit 1\n", encoding="utf-8")
    hook.chmod(0o755)
    (vault / "a.md").write_text("a\n", encoding="utf-8")
    assert GitHistory(vault).record(_change("a.md")) is not None


# --- the refuse-list ---------------------------------------------------------------


@pytest.mark.parametrize(
    "rel",
    [
        ".env",
        ".envrc",
        "config/.env.local",
        "Agents/API_TOKEN.txt",
        "keys/client_secret.json",
        "credentials.json",
        "certs/server.PEM",
        "deploy.key",
        ".ssh/id_rsa",
        "id_rsa.pub",
    ],
)
def test_refused_matches_the_basename_case_insensitively(rel: str) -> None:
    assert refused(rel)


@pytest.mark.parametrize("rel", ["Notes/robin.md", "Companies/acme/README.md", "keyboard.md", "monkey.md"])
def test_refused_leaves_ordinary_files_alone(rel: str) -> None:
    assert not refused(rel)


@pytest.mark.parametrize(
    "rel",
    [
        "Researches/7-x/artifacts/token-efficient-bibliometrics.md",
        "Researches/7-x/claims/12-per-token-credit-rates.md",
        "Researches/8-secret-scanning/artifacts/secret-scanning-comparison.md",
    ],
)
def test_a_note_named_for_tokens_or_secrets_is_not_refused(rel: str) -> None:
    assert not refused(rel)


@pytest.mark.parametrize(
    "rel",
    [".env.md", "Notes/credentials.md", "Projects/a/artifacts/x.attachments/token-x.pdf", "Docs/x.attachments/token.md", "secret.txt"],
)
def test_notes_keep_the_other_patterns_and_non_notes_keep_all(rel: str) -> None:
    assert refused(rel)


def test_a_note_about_tokens_commits(tmp_path: Path) -> None:
    vault = _vault(tmp_path)
    (vault / "Notes").mkdir()
    (vault / "Notes" / "token-costs.md").write_text("a\n", encoding="utf-8")
    assert GitHistory(vault).record(_change("Notes/token-costs.md")) is not None


def test_a_refused_path_is_not_staged_and_the_rest_commits(tmp_path: Path) -> None:
    vault = _vault(tmp_path)
    (vault / "a.md").write_text("a\n", encoding="utf-8")
    (vault / ".env").write_text("SECRET=1\n", encoding="utf-8")
    history = GitHistory(vault)

    sha = history.record(_change("a.md", ".env"))

    assert sha is not None
    assert _files(vault, sha) == ["a.md"]
    assert ".env" not in _git(vault, "ls-files")
    assert history.health().refused == (".env",)


# --- best effort -------------------------------------------------------------------


def test_a_locked_index_degrades_history_and_leaves_the_lock(tmp_path: Path) -> None:
    vault = _vault(tmp_path)
    lock = vault / ".git" / "index.lock"
    lock.write_text("", encoding="utf-8")
    (vault / "a.md").write_text("a\n", encoding="utf-8")
    history = GitHistory(vault, retry_delay=0)

    assert history.record(_change("a.md")) is None

    assert history.health().degraded is True
    assert history.health().attempts == 3
    assert lock.exists()
    assert "a.md" in _git(vault, "status", "--porcelain")


def test_a_later_success_clears_degraded(tmp_path: Path) -> None:
    vault = _vault(tmp_path)
    lock = vault / ".git" / "index.lock"
    lock.write_text("", encoding="utf-8")
    (vault / "a.md").write_text("a\n", encoding="utf-8")
    history = GitHistory(vault, retry_delay=0)
    history.record(_change("a.md"))
    lock.unlink()

    assert history.record(_change("a.md")) is not None
    assert history.health().degraded is False


def test_a_vault_that_is_not_a_repository_records_nothing(tmp_path: Path) -> None:
    plain = tmp_path / "plain"
    plain.mkdir()
    (plain / "a.md").write_text("a\n", encoding="utf-8")
    history = GitHistory(plain)
    assert history.record(_change("a.md")) is None
    assert history.health().tracked is False


# --- dirty trees, log and read_at --------------------------------------------------


def test_record_dirty_stages_what_the_selector_keeps(tmp_path: Path) -> None:
    vault = _vault(tmp_path)
    (vault / "seed.md").write_text("edited in an editor\n", encoding="utf-8")
    (vault / "new.md").write_text("new\n", encoding="utf-8")
    (vault / "big.bin").write_bytes(b"\0" * 10)
    (vault / ".envrc").write_text("export X=1\n", encoding="utf-8")
    history = GitHistory(vault)

    result = history.record_dirty(
        "external edit", principal="fs", select=lambda entry: entry.path.endswith(".md") or entry.path == ".envrc"
    )

    assert result.commit is not None
    assert _files(vault, result.commit) == ["new.md", "seed.md"]
    assert result.refused == (".envrc",)
    trailers = _git(vault, "show", "-s", "--format=%(trailers:only,unfold)", result.commit)
    assert "A2kay-Principal: fs" in trailers


def test_log_finds_every_version_of_an_entity_across_a_rename(tmp_path: Path) -> None:
    vault = _vault(tmp_path)
    history = GitHistory(vault)
    (vault / "robin.md").write_text("v1\n", encoding="utf-8")
    first = history.record(_change("robin.md"))
    (vault / "robin.md").rename(vault / "robin-vale.md")
    second = history.record(_change("robin.md", "robin-vale.md"))

    versions = history.log("kay://entity/note/robin")

    assert [v.sha for v in versions] == [second, first]
    assert first is not None
    assert history.read_at("robin.md", first) == "v1\n"
    assert history.read_at("robin-vale.md", first) is None


def test_null_history_records_nothing(tmp_path: Path) -> None:
    history = NullHistory()
    assert history.record(_change("a.md")) is None
    assert history.log("kay://entity/note/robin") == []
    assert history.health().tracked is False


def test_a_vault_with_no_repository_is_untracked(tmp_path: Path) -> None:
    vault = tmp_path / "plain"
    vault.mkdir()
    history = GitHistory(vault)
    assert is_repo(vault) is False
    assert history.health().tracked is False
    assert history.record(_change("a.md")) is None
    assert history.read_at("a.md", "HEAD") is None


def test_a_vault_inside_an_ancestor_repository_is_tracked(tmp_path: Path) -> None:
    repo = _vault(tmp_path)
    nested = repo / "Notes" / "deep"
    nested.mkdir(parents=True)
    assert is_repo(nested)
    assert git_dir(nested) == repo / ".git"


def test_a_git_file_points_at_the_git_dir(tmp_path: Path) -> None:
    """A linked worktree or a submodule has a `.git` file; both spellings of its target count."""
    real = tmp_path / "elsewhere" / "worktrees" / "vault"
    real.mkdir(parents=True)
    vault = tmp_path / "vault"
    vault.mkdir()
    (vault / ".git").write_text(f"gitdir: {real}\n", encoding="utf-8")
    assert git_dir(vault) == real
    (vault / ".git").write_text("gitdir: ../elsewhere/worktrees/vault\n", encoding="utf-8")
    assert git_dir(vault) == vault / "../elsewhere/worktrees/vault"
    assert is_repo(vault)
