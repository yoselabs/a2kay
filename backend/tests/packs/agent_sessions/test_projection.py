"""The conversation body: a stub (first words, first reply, last reply) that points at the archive for the rest."""

from __future__ import annotations

from typing import TYPE_CHECKING

from a2kay.packs.agent_sessions.projection import STUB_CHARS, render
from a2kay.packs.agent_sessions.transcript import Transcript, Turn

if TYPE_CHECKING:
    from a2kay.packs.agent_sessions.transcript import Role


def _transcript(*turns: tuple[Role, str]) -> Transcript:
    made = tuple(Turn(offset=i * 100, role=role, text=text, at="2026-11-20T03:03:48Z") for i, (role, text) in enumerate(turns))
    return Transcript("s-1", "cli", "/work/acme", "main", "2026-11-20T03:03:48Z", "2026-11-20T04:00:00Z", made)


def _render(transcript: Transcript) -> str:
    return render(transcript, channel="Claude Code", locator="s3://acme/snapshots/ab.tar.zst", member="projects/-x/s1.jsonl")


def test_a_long_session_keeps_the_first_words_the_first_reply_and_the_last_reply() -> None:
    body = _render(
        _transcript(
            ("owner", "Fix the build"),
            ("tool", "Bash: ls"),
            ("agent", "Looking at the failing step."),
            ("owner", "middle question"),
            ("agent", "middle answer"),
            ("tool", "Bash: make"),
            ("agent", "All green now."),
        )
    )

    assert "s3://acme/snapshots/ab.tar.zst" in body
    assert "Fix the build" in body
    assert "Looking at the failing step." in body
    assert "All green now." in body
    assert "middle" not in body
    assert "Bash:" not in body
    assert "…" in body
    assert "7 turns are in the archive" in body
    assert body.index("Fix the build") < body.index("Looking at") < body.index("turns are in the archive") < body.index("All green")


def test_offsets_point_at_each_shown_turn() -> None:
    body = _render(_transcript(("owner", "a"), ("agent", "b"), ("owner", "c"), ("agent", "d")))

    assert "**Owner** `@0`" in body
    assert "**Agent** `@100`" in body
    assert "**Agent** `@300`" in body


def test_injected_hook_text_is_not_the_first_owner_message() -> None:
    body = _render(_transcript(("owner", "<system-reminder>worktree</system-reminder>"), ("owner", "the real ask"), ("agent", "ok")))

    assert "the real ask" in body
    assert "worktree" not in body


def test_a_short_session_repeats_nothing_and_has_no_gap() -> None:
    body = _render(_transcript(("owner", "hello"), ("agent", "hi there")))

    assert body.count("hi there") == 1
    assert body.count("hello") == 1
    assert "…" not in body
    assert "in the archive" not in body


def test_an_agent_that_only_ran_tools_has_no_reply_to_show() -> None:
    body = _render(_transcript(("owner", "go"), ("tool", "Bash: ls"), ("tool", "Bash: pwd")))

    assert "go" in body
    assert "**Agent**" not in body
    assert "2 turns are in the archive" not in body  # the gap note counts every turn
    assert "3 turns are in the archive" in body


def test_each_shown_message_is_capped_and_the_body_stays_small() -> None:
    long = "q" * 1_900
    tools: list[tuple[Role, str]] = [("tool", "t")] * 500
    body = _render(_transcript(("owner", long), ("agent", long), *tools, ("agent", long)))

    assert body.count("q") <= 3 * STUB_CHARS
    assert len(body) < 6_000


def test_link_markup_is_defused() -> None:
    body = _render(_transcript(("owner", "see [[ghost/page]] and [a](b)"), ("agent", "[[[x]]]"), ("agent", "z"), ("agent", "[[last]]")))

    assert "[[" not in body
    assert "](" not in body
