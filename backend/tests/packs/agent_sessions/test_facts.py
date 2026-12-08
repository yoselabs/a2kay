"""The facts of a session: what an analysis of many sessions needs, read in one pass, for both harnesses."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

from any_objectstore import LocalStore

import a2kay.packs.agent_sessions.archive as archive_module
from a2kay.packs.agent_sessions.archive import run_archive
from a2kay.packs.agent_sessions.discover import discover_sessions
from a2kay.packs.agent_sessions.facts import extract_facts
from a2kay.packs.agent_sessions.markers import facts_key, put_facts
from tests._helpers import as_map, dig
from tests.packs.agent_sessions._tree import SLUG, codex_id, write_codex, write_desktop, write_subagent

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence
    from pathlib import Path

    import pytest


def _usage(i: int, o: int, read: int = 0, write: int = 0) -> dict[str, int]:
    return {"input_tokens": i, "output_tokens": o, "cache_read_input_tokens": read, "cache_creation_input_tokens": write}


def _line(kind: str, **fields: object) -> str:
    return json.dumps({"type": kind, "timestamp": "2026-11-20T03:03:48.000Z", "cwd": "/work/acme", **fields}) + "\n"


def _assistant(mid: str, model: str, blocks: Sequence[Mapping[str, object]], usage: dict[str, int]) -> str:
    return _line("assistant", message={"id": mid, "model": model, "content": blocks, "usage": usage})


def _claude(tmp_path: Path, sid: str, *lines: str) -> Path:
    home = tmp_path / "h"
    path = home / "projects" / SLUG / f"{sid}.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(lines), encoding="utf-8")
    return home


def _facts(home: Path, sid: str, **roots: Path) -> dict[str, object]:
    sessions = discover_sessions(claude_home=home, desktop_dir=roots.get("desktop"), seed_dir=None, codex_home=roots.get("codex"))
    return extract_facts(next(s for s in sessions if s.id == sid))


def test_a_message_split_over_lines_counts_its_usage_once(tmp_path: Path) -> None:
    text, tool = {"type": "text", "text": "ok"}, {"type": "tool_use", "name": "Bash", "input": {"command": "ls"}}
    home = _claude(
        tmp_path,
        "s-1",
        _line("user", entrypoint="cli", version="2.1.210", gitBranch="main", message={"role": "user", "content": "Fix the build"}),
        _assistant("m1", "claude-opus-5-5", [text], _usage(10, 5, 100, 20)),
        _assistant("m1", "claude-opus-5-5", [tool], _usage(10, 5, 100, 20)),  # the same message, its second line
        _assistant("m2", "claude-sonnet-5-5", [tool], _usage(1, 2)),
    )

    facts = _facts(home, "s-1")

    assert facts["models"] == {
        "claude-opus-5-5": {"cache_read": 100, "cache_write": 20, "input": 10, "messages": 1, "output": 5},
        "claude-sonnet-5-5": {"cache_read": 0, "cache_write": 0, "input": 1, "messages": 1, "output": 2},
    }
    assert (facts["harness"], facts["entrypoint"], facts["versions"], facts["branch"], facts["cwd"]) == (
        "claude",
        "cli",
        ["2.1.210"],
        "main",
        "/work/acme",
    )
    assert facts["turns"] == {"owner": 1, "assistant": 2}
    assert facts["tools"] == {"Bash": 2}


def test_commands_skills_compactions_errors_and_active_time(tmp_path: Path) -> None:
    skill = {"type": "tool_use", "name": "Skill", "input": {"skill": "my-language"}}
    home = _claude(
        tmp_path,
        "s-1",
        _line("user", message={"role": "user", "content": "<command-name>/model</command-name> sonnet"}),
        _line("user", message={"role": "user", "content": "<command-name>/compact</command-name>"}),
        _line("user", message={"role": "user", "content": "<command-name>/model</command-name>"}),
        _assistant("m1", "claude-opus-5-5", [skill], _usage(1, 1)),
        _line("user", message={"role": "user", "content": [{"type": "tool_result", "content": "ok"}]}),  # a tool's answer is not a turn
        _line("system", subtype="turn_duration", durationMs=1500),
        _line("system", subtype="turn_duration", durationMs=500),
        _line("system", subtype="compact_boundary"),
        _line("system", subtype="api_error"),
        _line("system", subtype="api_error"),
    )

    facts = _facts(home, "s-1")

    assert facts["commands"] == {"/compact": 1, "/model": 2}
    assert facts["skills"] == {"my-language": 1}
    assert (facts["active_ms"], facts["compactions"], facts["api_errors"]) == (2000, 1, 2)
    assert dig(facts, "turns", "owner") == 3


def test_reasoning_is_counted_by_what_it_holds(tmp_path: Path) -> None:
    blocks = [
        {"type": "thinking", "thinking": "Weigh the options.", "signature": "s" * 40},
        {"type": "thinking", "thinking": "", "signature": "x" * 100},
        {"type": "redacted_thinking", "data": "d" * 10},
    ]
    home = _claude(tmp_path, "s-1", _assistant("m1", "claude-opus-5-5", blocks, _usage(1, 1)))

    assert _facts(home, "s-1")["reasoning"] == {"blocks": 3, "with_text": 1, "text_chars": 18, "opaque_chars": 150}


def test_subagents_and_the_desktop_record_are_part_of_the_session(tmp_path: Path) -> None:
    home = _claude(tmp_path, "s-1", _assistant("m1", "claude-opus-5-5", [], _usage(1, 1)))
    sub = write_subagent(home, "s-1")
    sub.write_text(_assistant("sub-1", "claude-haiku-5-5", [], _usage(7, 3)), encoding="utf-8")
    desktop = tmp_path / "d"
    record = write_desktop(desktop, "s-1")
    record.write_text(
        json.dumps({"cliSessionId": "s-1", "model": "claude-opus-5-5", "effort": "high", "title": "A fictional chat"}), encoding="utf-8"
    )

    facts = _facts(home, "s-1", desktop=desktop)

    assert facts["subagents"] == 1
    assert set(as_map(facts["models"])) == {"claude-opus-5-5", "claude-haiku-5-5"}
    assert facts["desktop"] == {"effort": "high", "model": "claude-opus-5-5", "title": "A fictional chat"}


def test_a_codex_session_counts_tokens_per_model_and_its_encrypted_reasoning(tmp_path: Path) -> None:
    codex = tmp_path / "codex"
    path = write_codex(codex, codex_id(1), prompts=("Draft", "Shorter"))
    extra = [
        {"type": "turn_context", "payload": {"model": "gpt-6.1-sol", "effort": "medium"}},
        {
            "type": "token_usage_record",
            "payload": {"usage": {"input_tokens": 100, "cached_input_tokens": 40, "output_tokens": 9, "reasoning_output_tokens": 4}},
        },
        {"type": "turn_context", "payload": {"model": "gpt-6-luna"}},
        {"type": "token_usage_record", "payload": {"usage": {"input_tokens": 5, "output_tokens": 1}}},
        {"type": "response_item", "payload": {"type": "reasoning", "summary": [], "encrypted_content": "e" * 30}},
        {"type": "event_msg", "payload": {"type": "task_complete", "duration_ms": 2500}},
    ]
    with path.open("a", encoding="utf-8") as fh:
        fh.writelines(json.dumps(line) + "\n" for line in extra)

    facts = _facts(tmp_path / "none", codex_id(1), codex=codex)

    assert (facts["harness"], facts["entrypoint"], facts["efforts"], facts["active_ms"]) == ("codex", "Codex Desktop", ["medium"], 2500)
    assert dig(facts, "models", "gpt-6.1-sol") == {
        "cache_read": 40,
        "cache_write": 0,
        "input": 100,
        "messages": 1,
        "output": 9,
        "reasoning": 4,
    }
    assert dig(facts, "models", "gpt-6-luna", "input") == 5
    assert facts["reasoning"] == {"blocks": 1, "with_text": 0, "text_chars": 0, "opaque_chars": 30}
    assert dig(facts, "turns", "owner") == 2
    assert facts["tools"] == {"shell": 2}


def test_an_archived_codex_rollout_has_the_same_facts(tmp_path: Path) -> None:
    live = _facts(tmp_path / "none", codex_id(1), codex=_codex_home(tmp_path / "a"))
    archived = _facts(tmp_path / "none", codex_id(1), codex=_codex_home(tmp_path / "b", archived=True))

    assert archived == live


def _codex_home(root: Path, *, archived: bool = False) -> Path:
    write_codex(root, codex_id(1), archived=archived)
    return root


def test_a_transcript_cut_mid_write_still_has_facts(tmp_path: Path) -> None:
    home = _claude(tmp_path, "s-1", _assistant("m1", "claude-opus-5-5", [], _usage(1, 1)), '{"type": "assistant", "mess')

    assert dig(_facts(home, "s-1"), "turns", "assistant") == 1


def test_the_archive_run_writes_one_facts_object_per_snapshot(tmp_path: Path) -> None:
    home = _claude(tmp_path, "s-1", _assistant("m1", "claude-opus-5-5", [], _usage(1, 1)))
    store = LocalStore(tmp_path / "store")

    report = run_archive(
        discover_sessions(claude_home=home, desktop_dir=None, seed_dir=None), store=store, state_dir=tmp_path / "state", batch=10
    )

    (marker,) = [o.key for o in store.list("sessions/s-1/")]
    sha = marker.rsplit("/", 1)[1].removesuffix(".json")
    written = json.loads(store.read(facts_key("s-1", sha)))
    assert (report.uploaded, report.facts_failed) == (1, 0)
    assert (written["facts_version"], written["session"], written["models"]["claude-opus-5-5"]["output"]) == (1, "s-1", 1)


def test_a_facts_failure_never_fails_the_snapshot(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    home = _claude(tmp_path, "s-1", _assistant("m1", "claude-opus-5-5", [], _usage(1, 1)))
    store = LocalStore(tmp_path / "store")

    def boom(_: object) -> dict[str, object]:
        msg = "unreadable"
        raise ValueError(msg)

    monkeypatch.setattr(archive_module, "extract_facts", boom)

    report = run_archive(
        discover_sessions(claude_home=home, desktop_dir=None, seed_dir=None), store=store, state_dir=tmp_path / "state", batch=10
    )

    assert (report.uploaded, report.failed, report.facts_failed) == (1, 0, 1)
    assert not list(store.list("facts/"))


def test_facts_written_twice_with_different_content_keep_the_first(tmp_path: Path) -> None:
    store = LocalStore(tmp_path / "store")

    put_facts(store, "s-1", "a" * 64, b'{"remote": null}')
    put_facts(store, "s-1", "a" * 64, b'{"remote": "github.com/acme/widgets"}')  # the repo got a remote after the first run

    assert store.read(facts_key("s-1", "a" * 64)) == b'{"remote": null}'
