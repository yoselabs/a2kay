"""The Codex rollout reader: the person's turns, not the injected context; live and archived read the same."""

from __future__ import annotations

from typing import TYPE_CHECKING

from a2kay.packs.agent_sessions.codex import peek_originator, read_codex
from a2kay.packs.agent_sessions.discover import discover_sessions
from tests.packs.agent_sessions._tree import codex_id, write_codex, write_session

if TYPE_CHECKING:
    from pathlib import Path


def test_only_what_the_person_typed_is_an_owner_turn(tmp_path: Path) -> None:
    path = write_codex(tmp_path, codex_id(1), prompts=("Draft the release notes", "Shorter"))

    transcript = read_codex(path)

    assert [(t.role, t.text) for t in transcript.turns if t.role == "owner"] == [("owner", "Draft the release notes"), ("owner", "Shorter")]
    assert [t.text for t in transcript.turns if t.role == "agent"] == ["Done: Draft the release notes", "Done: Shorter"]
    assert [t.text for t in transcript.turns if t.role == "tool"] == ["shell: ls -la"] * 2
    assert (transcript.session_id, transcript.entrypoint, transcript.cwd) == (codex_id(1), "Codex Desktop", "/work/acme")
    assert transcript.first_human_at == "2026-11-25T16:04:12.022Z"
    assert transcript.human_started


def test_an_archived_rollout_reads_like_the_live_one(tmp_path: Path) -> None:
    live = read_codex(write_codex(tmp_path / "a", codex_id(1)))
    archived = read_codex(write_codex(tmp_path / "b", codex_id(1), archived=True))

    assert archived == live


def test_a_program_that_runs_codex_is_not_a_person(tmp_path: Path) -> None:
    path = write_codex(tmp_path, codex_id(1), originator="codex_exec")

    assert peek_originator(path) == "codex_exec"
    assert not read_codex(path).human_started


def test_a_rollout_with_no_typed_turn_is_not_human_started(tmp_path: Path) -> None:
    assert not read_codex(write_codex(tmp_path, codex_id(1), prompts=())).human_started


def test_a_line_cut_mid_write_is_skipped(tmp_path: Path) -> None:
    path = write_codex(tmp_path, codex_id(1))
    with path.open("ab") as fh:
        fh.write(b'{"type": "response_item", "payl')

    assert read_codex(path).human_started


def test_discovery_finds_live_and_archived_rollouts_by_their_id(tmp_path: Path) -> None:
    write_codex(tmp_path / "codex", codex_id(1))
    write_codex(tmp_path / "codex", codex_id(2), archived=True)
    write_session(tmp_path / "claude", "c-1")

    found = discover_sessions(claude_home=tmp_path / "claude", desktop_dir=None, seed_dir=None, codex_home=tmp_path / "codex")

    by_id = {s.id: s for s in found}
    assert {s.id for s in found} == {codex_id(1), codex_id(2), "c-1"}
    assert (by_id[codex_id(1)].source, by_id["c-1"].source) == ("codex", "claude")
    assert by_id[codex_id(2)].files[0].arcname.startswith("codex/archived_sessions/")


def test_a_rollout_both_live_and_archived_is_one_session(tmp_path: Path) -> None:
    write_codex(tmp_path, codex_id(1))
    write_codex(tmp_path, codex_id(1), archived=True)

    found = discover_sessions(claude_home=tmp_path / "none", desktop_dir=None, seed_dir=None, codex_home=tmp_path)

    (session,) = found
    assert session.source == "codex"
    assert len(session.files) == 2  # the larger copy leads, the other comes along: nothing is dropped


def test_a_rollout_compressed_in_place_under_sessions_is_found(tmp_path: Path) -> None:
    packed = write_codex(tmp_path / "elsewhere", codex_id(1), archived=True)
    home = tmp_path / "codex"
    target = home / "sessions" / "2026" / "10" / "22" / packed.name
    target.parent.mkdir(parents=True)
    packed.rename(target)

    (session,) = discover_sessions(claude_home=tmp_path / "none", desktop_dir=None, seed_dir=None, codex_home=home)

    assert (session.id, session.source) == (codex_id(1), "codex")
    assert session.files[0].arcname == f"codex/sessions/2026/10/22/{packed.name}"
    assert read_codex(session.files[0].path).human_started
