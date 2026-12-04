"""Finding every agent session on the machine: CLI, Desktop, ssh-* folders and the seed working tree."""

from __future__ import annotations

from typing import TYPE_CHECKING

from a2kay.packs.agent_sessions.discover import discover_sessions
from tests.packs.agent_sessions._tree import write_desktop, write_file_history, write_session, write_subagent

if TYPE_CHECKING:
    from pathlib import Path


def test_a_session_gathers_its_subagents_file_history_and_desktop_record(tmp_path: Path) -> None:
    home, desktop = tmp_path / "claude", tmp_path / "desktop"
    write_session(home, "s1")
    write_subagent(home, "s1")
    write_file_history(home, "s1")
    write_desktop(desktop, "s1")

    (session,) = discover_sessions(claude_home=home, desktop_dir=desktop, seed_dir=None)

    assert session.id == "s1"
    assert sorted(f.arcname for f in session.files) == [
        "desktop/local_0001.json",
        "file-history/s1/abc123@v1",
        "projects/-Users-robin-Workspaces-acme/s1.jsonl",
        "projects/-Users-robin-Workspaces-acme/s1/subagents/agent-1.jsonl",
    ]


def test_sessions_come_newest_first(tmp_path: Path) -> None:
    write_session(tmp_path, "old", mtime=1_000)
    write_session(tmp_path, "new", mtime=3_000)
    write_session(tmp_path, "mid", mtime=2_000)

    assert [s.id for s in discover_sessions(claude_home=tmp_path, desktop_dir=None, seed_dir=None)] == ["new", "mid", "old"]


def test_an_ssh_project_folder_is_a_project_like_any_other(tmp_path: Path) -> None:
    write_session(tmp_path, "remote-1", slug="ssh-devbox-home-robin-acme")

    (session,) = discover_sessions(claude_home=tmp_path, desktop_dir=None, seed_dir=None)

    assert session.slug == "ssh-devbox-home-robin-acme"


def test_the_seed_tree_adds_sessions_the_machine_no_longer_has(tmp_path: Path) -> None:
    home, seed = tmp_path / "claude", tmp_path / "seed"
    write_session(home, "local-only")
    write_session(seed / "mac-1" / "sessions", "seed-only", slug="-Users-robin-old", under="")

    sessions = discover_sessions(claude_home=home, desktop_dir=None, seed_dir=seed)

    assert sorted(s.id for s in sessions) == ["local-only", "seed-only"]


def test_a_session_in_both_places_is_one_session_the_larger_copy_wins(tmp_path: Path) -> None:
    home, seed = tmp_path / "claude", tmp_path / "seed"
    write_session(home, "both", turns=5)
    write_session(seed / "mac-1" / "sessions", "both", turns=2, under="")

    (session,) = discover_sessions(claude_home=home, desktop_dir=None, seed_dir=seed)

    assert next(f for f in session.files if f.arcname.endswith("both.jsonl")).path == home / "projects" / session.slug / "both.jsonl"


def test_the_fingerprint_changes_when_a_session_grows_and_only_then(tmp_path: Path) -> None:
    path = write_session(tmp_path, "s1", mtime=1_000)
    (before,) = discover_sessions(claude_home=tmp_path, desktop_dir=None, seed_dir=None)
    (same,) = discover_sessions(claude_home=tmp_path, desktop_dir=None, seed_dir=None)
    with path.open("a", encoding="utf-8") as fh:
        fh.write('{"type":"user","n":9}\n')
    (grown,) = discover_sessions(claude_home=tmp_path, desktop_dir=None, seed_dir=None)

    assert before.fingerprint == same.fingerprint
    assert grown.fingerprint != before.fingerprint


def test_a_missing_root_is_an_empty_machine_not_an_error(tmp_path: Path) -> None:
    assert discover_sessions(claude_home=tmp_path / "nope", desktop_dir=tmp_path / "nope2", seed_dir=tmp_path / "nope3") == []


def test_a_file_only_the_seed_copy_has_comes_along_with_the_fuller_transcript(tmp_path: Path) -> None:
    home, seed = tmp_path / "claude", tmp_path / "seed"
    write_session(home, "both", turns=5)
    write_session(seed / "mac-1" / "sessions", "both", turns=2, under="")
    write_subagent(seed / "mac-1" / "sessions", "both", "agent-9", under="")

    (session,) = discover_sessions(claude_home=home, desktop_dir=None, seed_dir=seed)

    assert any(f.arcname.endswith("/both/subagents/agent-9.jsonl") for f in session.files)
