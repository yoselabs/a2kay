"""History: the git adapter behind every write (server-owned-history D2, D5, D6, D8).

Real repos under ``tmp_path``; no subprocess mocking. The vault is a git work tree the
server owns; these tests drive :class:`GitHistory` directly with the :class:`Change` a write
scope would hand it.
"""

from __future__ import annotations

import subprocess
import sys
import threading
from dataclasses import dataclass
from typing import TYPE_CHECKING, override

import git_porcelain as git
import pytest

from a2kay.core.write_scope import Change
from a2kay.services import git_write_lock
from a2kay.services.history import GitHistory, NullHistory, refused
from tests._history import RecordingHistory

if TYPE_CHECKING:
    from collections.abc import Callable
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


def _rows(group: str, *rels: str) -> list[object]:
    return [pytest.param(rel, id=f"{group}:{rel}") for rel in rels]


@pytest.mark.parametrize(
    "rel",
    [
        *_rows(
            "basename",
            ".env",
            ".envrc",
            "config/.env.local",
            "keys/client_secret.json",
            "credentials.json",
            ".aws/credentials",
            "certs/server.PEM",
            "deploy.key",
            ".ssh/id_rsa",
            ".ssh/id_ed25519",
            ".npmrc",
            ".pypirc",
            ".netrc",
            ".git-credentials",
        ),
        *_rows(
            "a_secret_file_name_note_or_attachment",
            ".env.md",
            "Docs/x.attachments/.env",
            "Docs/x.attachments/id_rsa",
            "Docs/x.attachments/server.pem",
        ),
    ],
)
def test_refused_matches_the_basename_case_insensitively(rel: str) -> None:
    assert refused(rel)


@pytest.mark.parametrize(
    "rel",
    [
        *_rows(
            "ordinary_files", "Notes/robin.md", "Companies/acme/README.md", "keyboard.md", "monkey.md", ".ssh/id_rsa.pub", "environment.md"
        ),
        *_rows(
            "a_note_named_for_tokens_or_secrets",
            "Researches/7-x/artifacts/token-efficient-bibliometrics.md",
            "Researches/7-x/claims/12-per-token-credit-rates.md",
            "Researches/8-secret-scanning/artifacts/secret-scanning-comparison.md",
        ),
        # secret-names: one list for every file, and it names secret files, not secret words.
        *_rows(
            "a_name_that_only_mentions_a_secret_note_or_attachment",
            "Notes/credentials.md",
            "Projects/a/artifacts/x.attachments/token-x.pdf",
            "Docs/x.attachments/token.md",
            "secret.txt",
            "Agents/API_TOKEN.txt",
            "Notes/password-policy.md",
        ),
    ],
)
def test_refused_leaves_ordinary_files_alone(rel: str) -> None:
    assert not refused(rel)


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


def test_a_given_up_commit_is_pending_and_the_next_commit_makes_it_first(tmp_path: Path) -> None:
    vault = _vault(tmp_path)
    lock = vault / ".git" / "index.lock"
    lock.write_text("", encoding="utf-8")
    (vault / "a.md").write_text("a\n", encoding="utf-8")
    history = GitHistory(vault, retry_delay=0)
    history.record(_change("a.md", label="entity.create note/a"))
    assert history.health().pending == ("a.md",)
    lock.unlink()
    (vault / "b.md").write_text("b\n", encoding="utf-8")

    sha = history.record(_change("b.md", label="entity.create note/b"))

    assert sha is not None
    assert _files(vault, sha) == ["b.md"]
    assert _files(vault, "HEAD~1") == ["a.md"]
    assert _git(vault, "log", "-1", "--format=%s", "HEAD~1").strip() == "entity.create note/a"
    assert history.health().degraded is False
    assert history.health().pending == ()
    assert _git(vault, "status", "--porcelain") == ""


def test_a_path_changed_again_goes_with_the_later_change(tmp_path: Path) -> None:
    # The file holds the later change's content now: committing it under the earlier
    # label would credit the wrong change and leave the later one with no commit.
    vault = _vault(tmp_path)
    lock = vault / ".git" / "index.lock"
    lock.write_text("", encoding="utf-8")
    (vault / "a.md").write_text("a1\n", encoding="utf-8")
    (vault / "b.md").write_text("b\n", encoding="utf-8")
    history = GitHistory(vault, retry_delay=0)
    history.record(_change("a.md", "b.md", label="first"))
    lock.unlink()
    (vault / "a.md").write_text("a2\n", encoding="utf-8")

    sha = history.record(_change("a.md", label="second"))

    assert sha is not None
    assert _files(vault, sha) == ["a.md"]
    assert _git(vault, "log", "-1", "--format=%s", "HEAD~1").strip() == "first"
    assert _files(vault, "HEAD~1") == ["b.md"]
    assert _git(vault, "status", "--porcelain") == ""


def test_history_stays_degraded_while_a_given_up_commit_waits(tmp_path: Path) -> None:
    vault = _vault(tmp_path)
    lock = vault / ".git" / "index.lock"
    lock.write_text("", encoding="utf-8")
    (vault / "a.md").write_text("a\n", encoding="utf-8")
    history = GitHistory(vault, retry_delay=0)
    history.record(_change("a.md"))
    (vault / "b.md").write_text("b\n", encoding="utf-8")

    assert history.record(_change("b.md")) is None

    assert history.health().degraded is True
    assert history.health().pending == ("a.md", "b.md")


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


# --- path shapes: what each shape a verb emits does in history (use-case-layer §3a-revised, 3)
#
# Each row runs through the recording history (refused(), _screen, trailers; no git) and,
# marked `git`, through a real repository: the two must commit the same paths. A new kind of
# name gets its row here.


@dataclass(frozen=True)
class Shape:
    #: Files committed before the write.
    before: tuple[str, ...]
    #: Files on disk after it.
    after: tuple[str, ...]
    #: What the write scope hands history; `{vault}/` is the vault's absolute path.
    touched: tuple[str, ...]
    committed: tuple[str, ...]
    refused: tuple[str, ...] = ()


_ATT = "Projects/acme/README.attachments"

SHAPES: dict[str, Shape] = {
    "root note": Shape((), ("robin.md",), ("robin.md",), ("robin.md",)),
    "note in an attachments folder": Shape((), (f"{_ATT}/minutes.md",), (f"{_ATT}/minutes.md",), (f"{_ATT}/minutes.md",)),
    "note named secret-plan": Shape((), ("Notes/secret-plan.md",), ("Notes/secret-plan.md",), ("Notes/secret-plan.md",)),
    "note named token": Shape((), ("Notes/token.md",), ("Notes/token.md",), ("Notes/token.md",)),
    # secret-names (a2kay-npdx): a name that only mentions a secret commits, attachment or note.
    "attachment named token.png": Shape((), (f"{_ATT}/token.png",), (f"{_ATT}/token.png",), (f"{_ATT}/token.png",)),
    "attachment named secret-plan.md": Shape((), (f"{_ATT}/secret-plan.md",), (f"{_ATT}/secret-plan.md",), (f"{_ATT}/secret-plan.md",)),
    "attachment named id_rsa.pub": Shape((), (f"{_ATT}/id_rsa.pub",), (f"{_ATT}/id_rsa.pub",), (f"{_ATT}/id_rsa.pub",)),
    # A verb refuses these before writing; history still refuses them when they arrive by hand.
    "attachment named .env": Shape((), (f"{_ATT}/.env",), (f"{_ATT}/.env",), (), (f"{_ATT}/.env",)),
    "attachment named id_rsa": Shape((), (f"{_ATT}/id_rsa",), (f"{_ATT}/id_rsa",), (), (f"{_ATT}/id_rsa",)),
    "plain attachment": Shape((), (f"{_ATT}/photo.png",), (f"{_ATT}/photo.png",), (f"{_ATT}/photo.png",)),
    ".env beside a note": Shape(
        (), ("Notes/robin.md", "Notes/.env"), ("Notes/robin.md", "Notes/.env"), ("Notes/robin.md",), ("Notes/.env",)
    ),
    "move": Shape(
        ("Notes/robin.md",), ("Notes/robin-vale.md",), ("Notes/robin.md", "Notes/robin-vale.md"), ("Notes/robin-vale.md", "Notes/robin.md")
    ),
    "move of a refused path": Shape(
        ("a.attachments/server.pem",),
        ("b.attachments/server.pem",),
        ("a.attachments/server.pem", "b.attachments/server.pem"),
        (),
        ("a.attachments/server.pem", "b.attachments/server.pem"),
    ),
    "delete": Shape(("Notes/gone.md",), (), ("Notes/gone.md",), ("Notes/gone.md",)),
    "a2kay config": Shape((), (".a2kay/ontology/kind.yml",), (".a2kay/ontology/kind.yml",), (".a2kay/ontology/kind.yml",)),
    "absolute path inside the vault": Shape((), ("Notes/robin.md",), ("{vault}/Notes/robin.md",), ("Notes/robin.md",)),
    "absolute path outside the vault": Shape((), ("Notes/robin.md",), ("Notes/robin.md", "/elsewhere/robin.md"), ("Notes/robin.md",)),
}


def _touched(shape: Shape, vault: Path) -> tuple[str, ...]:
    return tuple(p.replace("{vault}", str(vault)) for p in shape.touched)


@pytest.mark.parametrize("name", SHAPES)
def test_a_shape_a_verb_emits_is_committed_or_refused(tmp_path: Path, name: str) -> None:
    shape = SHAPES[name]
    history = RecordingHistory(tmp_path)

    history.record(_change(*_touched(shape, tmp_path)))

    assert [sorted(c.paths) for c in history.commits] == ([sorted(shape.committed)] if shape.committed else [])
    assert sorted(history.health().refused) == sorted(shape.refused)
    for rel in shape.committed:
        assert not refused(rel)
    for rel in shape.refused:
        assert refused(rel)


@pytest.mark.git
@pytest.mark.parametrize("name", SHAPES)
def test_real_git_commits_what_the_recording_history_records(tmp_path: Path, name: str) -> None:
    shape = SHAPES[name]
    vault = _vault(tmp_path)
    for rel in shape.before:
        (vault / rel).parent.mkdir(parents=True, exist_ok=True)
        (vault / rel).write_text(f"{rel}\n", encoding="utf-8")
    if shape.before:
        _git(vault, "add", "-f", *shape.before)
        _git(vault, "commit", "-qm", "before")
        for rel in shape.before:
            (vault / rel).unlink()
    for rel in shape.after:
        (vault / rel).parent.mkdir(parents=True, exist_ok=True)
        (vault / rel).write_text(f"{rel} after\n", encoding="utf-8")

    sha = GitHistory(vault).record(_change(*_touched(shape, vault)))

    committed = sorted(_git(vault, "show", "--no-renames", "--name-only", "--format=", sha).split()) if sha else []
    assert committed == sorted(shape.committed)


def test_a_recorded_commit_carries_the_author_and_the_principal_trailer(tmp_path: Path) -> None:
    history = RecordingHistory(tmp_path)
    history.record(Change(paths=("a.md",), label="entity.create note/robin", principal="mcp:claude-code"))

    [made] = history.commits
    assert made.label == "entity.create note/robin"
    assert made.author == git.Identity("mcp:claude-code", "mcp-claude-code@a2kay.invalid")
    assert ("A2kay-Principal", "mcp:claude-code") in made.trailers


def test_the_scenario_invariant_names_a_refused_path_and_passes_a_clean_write(tmp_path: Path) -> None:
    clean, dirty = RecordingHistory(tmp_path), RecordingHistory(tmp_path)
    clean.record(_change("Notes/robin.md", "Notes/robin-vale.md"))
    dirty.record(_change("Notes/robin.md", "Notes/.env"))

    assert clean.problems() == []
    assert dirty.problems() == ["refused: ['Notes/.env']"]


@pytest.mark.parametrize(
    ("entries", "select", "committed", "refused_", "skipped"),
    [
        pytest.param(
            [git.StatusEntry("R ", "Notes/robin-vale.md", "Notes/robin.md")],
            None,
            ["Notes/robin-vale.md", "Notes/robin.md"],
            (),
            (),
            id="rename",
        ),
        pytest.param(
            [git.StatusEntry("R ", f"{_ATT}/photo.png", f"{_ATT}/server.pem")],
            None,
            [f"{_ATT}/photo.png"],
            (f"{_ATT}/server.pem",),
            (),
            id="rename from a refused name",
        ),
        pytest.param(
            [git.StatusEntry("??", "Notes/.env"), git.StatusEntry(" M", "Notes/robin.md")],
            None,
            ["Notes/robin.md"],
            ("Notes/.env",),
            (),
            id=".env beside a note",
        ),
        pytest.param([git.StatusEntry(" D", "Notes/gone.md")], None, ["Notes/gone.md"], (), (), id="delete"),
        pytest.param([git.StatusEntry("??", "Notes/token.md")], None, ["Notes/token.md"], (), (), id="note named token"),
        pytest.param(
            [git.StatusEntry("??", "big.bin"), git.StatusEntry("??", "a.md")],
            lambda e: e.path.endswith(".md"),
            ["a.md"],
            (),
            ("big.bin",),
            id="selector skips",
        ),
    ],
)
def test_record_dirty_over_each_status_shape(
    tmp_path: Path,
    entries: list[git.StatusEntry],
    select: Callable[[git.StatusEntry], bool] | None,
    committed: list[str],
    refused_: tuple[str, ...],
    skipped: tuple[str, ...],
) -> None:
    history = RecordingHistory(tmp_path, status=entries)

    result = history.record_dirty("external edit", principal="fs", select=select or (lambda _e: True))

    assert [sorted(c.paths) for c in history.commits] == [sorted(committed)]
    assert result.refused == refused_
    assert result.skipped == skipped


# --- the adapter contract on real git (use-case-layer §3a-revised, 4) ----------------
#
# Already proved elsewhere, so not repeated here:
# - a failing pre-commit hook, trailers, a locked index retried then degraded, and recovery
#   from it: the tests at the top of this file;
# - an LFS pointer, not the bytes: test_history_lfs.py;
# - the move trailer: test_history_write_path.py;
# - a merge in progress: test_history_services.py;
# - a recorder that raises: tests/core/test_write_scope.py.


@pytest.mark.git
def test_a_post_commit_hook_never_fires(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("GIT_CONFIG_COUNT")  # the suite turns hooks off; a2kay must do it itself
    vault = _vault(tmp_path)
    marker = tmp_path / "fired"
    hook = vault / ".git" / "hooks" / "post-commit"
    hook.write_text(f"#!/bin/sh\ntouch {marker}\n", encoding="utf-8")
    hook.chmod(0o755)
    (vault / "a.md").write_text("a\n", encoding="utf-8")

    assert GitHistory(vault).record(_change("a.md")) is not None
    assert not marker.exists()


@pytest.mark.git
def test_a_watcher_commit_beside_a_verb_commit_loses_nothing(tmp_path: Path) -> None:
    # The watcher's `git status` holds git's index lock while a verb commits (a2kay-mzfh).
    # The collision is forced: the status holds `index.lock` until the verb's commit is done
    # or two seconds have passed. A verb that does not wait for it gives up its commit.
    vault = _vault(tmp_path)
    in_status = threading.Event()
    verb_done = threading.Event()

    class SlowStatus(GitHistory):
        @override
        def _status(self) -> list[git.StatusEntry]:
            index_lock = vault / ".git" / "index.lock"
            index_lock.write_text("", encoding="utf-8")
            in_status.set()
            verb_done.wait(2)
            index_lock.unlink()
            return super()._status()

    history = SlowStatus(vault, retry_delay=0)
    (vault / "hand.md").write_text("h\n", encoding="utf-8")
    (vault / "verb.md").write_text("v\n", encoding="utf-8")

    def verb() -> None:
        in_status.wait(5)
        history.record(_change("verb.md"))
        verb_done.set()

    thread = threading.Thread(target=verb)
    thread.start()
    history.record_dirty("external edit", principal="fs", select=lambda e: e.path.startswith("hand"))
    thread.join()

    assert _git(vault, "status", "--porcelain") == ""
    assert history.health().degraded is False
    assert history.health().pending == ()


def test_a_commit_waits_for_another_process_holding_the_write_lock(tmp_path: Path) -> None:
    # A second a2kay process (CLI, job) runs git while it holds the vault's write lock. It
    # lets go when the commit is done or two seconds have passed; a commit that does not
    # wait for it meets `index.lock` and gives up.
    vault = _vault(tmp_path)
    lock_file = git_write_lock.lock_path(vault)
    assert lock_file is not None
    holder = subprocess.Popen(
        [
            sys.executable,
            "-c",
            "import fcntl, os, sys\n"
            "fd = os.open(sys.argv[1], os.O_RDWR | os.O_CREAT)\n"
            "fcntl.flock(fd, fcntl.LOCK_EX)\n"
            "open(sys.argv[2], 'w').close()\n"
            "print('held', flush=True)\n"
            "sys.stdin.read()\n"
            "os.unlink(sys.argv[2])\n",
            str(lock_file),
            str(vault / ".git" / "index.lock"),
        ],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
    )
    assert holder.stdin is not None
    assert holder.stdout is not None
    assert holder.stdout.readline().strip() == "held"
    (vault / "a.md").write_text("a\n", encoding="utf-8")
    shas: list[str | None] = []
    thread = threading.Thread(target=lambda: shas.append(GitHistory(vault, retry_delay=0).record(_change("a.md"))))
    thread.start()
    thread.join(2)
    holder.stdin.close()
    holder.wait(5)
    thread.join()

    assert shas[0] is not None
    assert _git(vault, "status", "--porcelain") == ""


def test_a_writer_that_never_gets_the_lock_queues_its_commit(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    vault = _vault(tmp_path)
    monkeypatch.setattr(git_write_lock, "TIMEOUT", 0.1)
    (vault / "a.md").write_text("a\n", encoding="utf-8")
    history = GitHistory(vault, retry_delay=0)
    held = threading.Event()
    release = threading.Event()

    def other_writer() -> None:
        with git_write_lock.git_write_lock(vault):
            held.set()
            release.wait(5)

    thread = threading.Thread(target=other_writer)
    thread.start()
    held.wait(5)
    try:
        assert history.record(_change("a.md")) is None
        assert history.health().degraded is True
        assert history.health().pending == ("a.md",)
    finally:
        release.set()
        thread.join()
