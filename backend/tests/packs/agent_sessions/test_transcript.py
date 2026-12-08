"""Reading a Claude Code transcript into the turns a person would call the conversation."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

from a2kay.packs.agent_sessions.projection import BODY_CHARS, render
from a2kay.packs.agent_sessions.projects import normalise_remote, project_for
from a2kay.packs.agent_sessions.transcript import peek_entrypoint, read_transcript

if TYPE_CHECKING:
    from pathlib import Path


def _write(path: Path, lines: list[dict[str, object]]) -> Path:
    path.write_text("".join(json.dumps(line) + "\n" for line in lines), encoding="utf-8")
    return path


def _user(text: str, at: str = "2026-11-20T03:03:48.287Z", **extra: object) -> dict[str, object]:
    return {
        "type": "user",
        "entrypoint": "cli",
        "cwd": "/work/acme",
        "gitBranch": "main",
        "timestamp": at,
        "message": {"role": "user", "content": text},
        **extra,
    }


def _agent(*blocks: dict[str, object], **extra: object) -> dict[str, object]:
    return {
        "type": "assistant",
        "timestamp": "2026-11-20T03:04:00.000Z",
        "message": {"role": "assistant", "content": list(blocks)},
        **extra,
    }


def test_owner_text_agent_text_and_tool_calls_are_the_turns(tmp_path: Path) -> None:
    path = _write(
        tmp_path / "s1.jsonl",
        [
            _user("fix the build"),
            _agent(
                {"type": "thinking", "thinking": "hmm"},
                {"type": "text", "text": "Looking."},
                {"type": "tool_use", "name": "Bash", "input": {"command": "ls  -la"}},
            ),
            {"type": "user", "message": {"role": "user", "content": [{"type": "tool_result", "content": "files"}]}},
        ],
    )

    transcript = read_transcript(path)

    assert [(t.role, t.text) for t in transcript.turns] == [("owner", "fix the build"), ("agent", "Looking."), ("tool", "Bash: ls -la")]
    assert (transcript.entrypoint, transcript.cwd, transcript.branch) == ("cli", "/work/acme", "main")
    assert transcript.first_human_at == "2026-11-20T03:03:48.287Z"
    assert transcript.human_started


def test_a_turn_remembers_where_its_line_starts(tmp_path: Path) -> None:
    path = _write(tmp_path / "s1.jsonl", [_user("one"), _user("two")])
    first, second = read_transcript(path).turns

    assert first.offset == 0
    assert path.read_bytes()[second.offset :].startswith(b'{"type": "user"')
    assert second.offset == len(path.read_bytes().splitlines(keepends=True)[0])


def test_subagent_and_meta_lines_are_not_the_conversation(tmp_path: Path) -> None:
    path = _write(tmp_path / "s1.jsonl", [_user("real"), _user("inline subagent", isSidechain=True), _user("harness note", isMeta=True)])

    assert [t.text for t in read_transcript(path).turns] == ["real"]


def test_a_program_driven_session_is_not_human_started(tmp_path: Path) -> None:
    path = _write(tmp_path / "s1.jsonl", [{**_user("batch job"), "entrypoint": "sdk-py"}])

    assert peek_entrypoint(path) == "sdk-py"
    assert not read_transcript(path).human_started


def test_a_session_with_no_typed_turn_is_not_human_started(tmp_path: Path) -> None:
    path = _write(
        tmp_path / "s1.jsonl", [{"type": "assistant", "entrypoint": "cli", "message": {"content": [{"type": "text", "text": "hi"}]}}]
    )

    assert not read_transcript(path).human_started


def test_a_line_cut_mid_write_is_skipped_not_fatal(tmp_path: Path) -> None:
    path = tmp_path / "s1.jsonl"
    path.write_text(json.dumps(_user("kept")) + '\n{"type": "user", "mess', encoding="utf-8")

    assert [t.text for t in read_transcript(path).turns] == ["kept"]


def test_the_projection_shows_offsets_and_defuses_wiki_links(tmp_path: Path) -> None:
    path = _write(tmp_path / "s1.jsonl", [_user("see [[ghost/page]]"), _agent({"type": "text", "text": "ok"})])

    body = render(read_transcript(path), channel="Claude Code", locator="s3://acme/snapshots/ab.tar.zst", member="projects/-x/s1.jsonl")

    assert "s3://acme/snapshots/ab.tar.zst" in body
    assert "**Owner** `@0`" in body
    assert "[[" not in body


def test_a_very_long_session_is_cut_with_a_note(tmp_path: Path) -> None:
    path = _write(tmp_path / "s1.jsonl", [_user("x" * 1_900) for _ in range(BODY_CHARS // 1_900 + 20)])

    body = render(read_transcript(path), channel="Claude Code", locator="file:///a", member="m")

    assert len(body) <= BODY_CHARS + 200
    assert "more turns are in the archive" in body


def test_remotes_are_compared_by_host_and_path() -> None:
    assert normalise_remote("git@github.com:Acme/Widgets.git") == "github.com/acme/widgets"
    assert normalise_remote("https://github.com/acme/widgets") == "github.com/acme/widgets"


def test_the_longest_folder_prefix_wins_and_an_unmapped_folder_has_no_project() -> None:
    mapping = {"/work": "project/everything", "/work/acme": "project/acme"}

    assert project_for(mapping, "/work/acme/src") == "project/acme"
    assert project_for(mapping, "/work/other") == "project/everything"
    assert project_for(mapping, "/elsewhere") is None
    assert project_for({}, "/work/acme") is None


def test_a_git_remote_in_the_map_matches_the_repository_the_session_ran_in(tmp_path: Path) -> None:
    repo = tmp_path / "widgets"
    (repo / ".git").mkdir(parents=True)
    (repo / ".git" / "config").write_text('[remote "origin"]\n\turl = git@github.com:acme/widgets.git\n', encoding="utf-8")

    assert project_for({"github.com/acme/widgets": "project/widgets"}, str(repo / "src")) == "project/widgets"
