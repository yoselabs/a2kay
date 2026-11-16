"""The model-output contract before any conversation can be changed."""

from __future__ import annotations

import hashlib
import json
from types import SimpleNamespace
from typing import Any

import pytest

from a2kay.bootstrap.jobs.write_call_minutes import _INSTRUCTIONS, _MODEL, _SPLIT_TAG, _draft, _prompt, _verdict
from a2kay.core.call_shortlist import Entry
from a2kay.core.typed_errors import InvalidArgumentError

_EMPTY = "## Summary\nA harbor call.\n\n## Decisions & agreements\n_(none)_\n\n## Action items\n_(none)_\n\n## Key facts\n_(none)_\n"


@pytest.mark.parametrize(
    "text",
    [
        "Not minutes.",
        _EMPTY.replace("## Action items\n_(none)_", "## Action items"),
        _EMPTY + "\n## Action items\n- [ ] (me) Send the tide report\n",
        "```markdown\n" + _EMPTY + "```\n",
        _EMPTY.replace("## Action items", "### Action items"),
        _EMPTY.replace("A harbor call.", "See [[Missing harbor]]."),
        _EMPTY.replace("A harbor call.", "See [the plan](../missing.md)."),
    ],
)
def test_a_draft_must_have_four_explicit_sections_without_hidden_or_empty_candidates(text: str) -> None:
    with pytest.raises(InvalidArgumentError):
        _draft(text)


def test_no_candidates_is_explicit_and_keeps_a_valid_body() -> None:
    assert _draft(_EMPTY) == _EMPTY


def _call(texts: dict[str, str], produced_at: dict[str, str]) -> tuple[Any, Any]:
    """A pending call holding one transcript attachment per name, and a context that serves their bytes."""
    data = {name: text.encode() for name, text in texts.items()}
    attachments = [SimpleNamespace(role="transcript", name=name, sha256=hashlib.sha256(raw).hexdigest()) for name, raw in data.items()]
    records = [{"file": name, "kind": "transcript", "produced_at": at} for name, at in produced_at.items()]
    held = SimpleNamespace(
        ref="conversation/2026-03-13_09-38-42Z",
        title="Call",
        body="",
        fields={"records": records, "speakers": []},
        meta=SimpleNamespace(attachments=attachments),
    )
    ctx = SimpleNamespace(attachment=lambda ref, name: SimpleNamespace(bytes=data[name]))
    return ctx, held


def _sent(prompt: str) -> list[str]:
    return [t["text"] for t in json.loads(prompt[prompt.index("{\n") if "{\n" in prompt else prompt.rindex('{"title"') :])["transcripts"]]


def test_a_re_transcribed_call_sends_only_its_newest_transcript() -> None:
    ctx, held = _call(
        {"a.transcript.md": "old words", "a.v3.md": "new words with S1"},
        {"a.transcript.md": "2026-04-21T13:35:18Z", "a.v3.md": "2026-10-07T11:58:13Z"},
    )
    assert _sent(_prompt(ctx, held)) == ["new words with S1"]


def test_the_newest_transcript_is_chosen_by_production_time_not_attachment_order() -> None:
    ctx, held = _call(
        {"b.v3.md": "new", "a.transcript.md": "old"},
        {"b.v3.md": "2026-10-07T11:58:13Z", "a.transcript.md": "2026-04-21T13:35:18Z"},
    )
    assert _sent(_prompt(ctx, held)) == ["new"]


def test_a_single_transcript_is_sent_as_before() -> None:
    ctx, held = _call({"a.transcript.md": "only"}, {})
    assert _sent(_prompt(ctx, held)) == ["only"]


def test_the_prompt_keeps_a_due_date_last_and_never_inferred() -> None:
    """A 2026-11-09 batch lost two calls' minutes to a note written after the date: the format check refuses it."""
    assert "only when the call states" in _INSTRUCTIONS
    assert "nothing after the date" in _INSTRUCTIONS


def test_the_prompt_keeps_the_action_items_section_to_item_lines() -> None:
    """A 2026-11-09 batch lost a call's minutes to an intro line the model copied under Action items."""
    assert "nothing else in that section" in _INSTRUCTIONS


def test_a_long_call_within_the_bound_is_sent_whole() -> None:
    """Calls of 90-250 KB were refused on 2026-11-09 though a model's context holds them."""
    ctx, held = _call({"a.v3.md": "x" * 150_000}, {})
    assert _sent(_prompt(ctx, held)) == ["x" * 150_000]


def test_a_call_over_the_bound_is_refused_not_truncated() -> None:
    ctx, held = _call({"a.v3.md": "x" * 260_000}, {})
    with pytest.raises(InvalidArgumentError, match="prompt bound"):
        _prompt(ctx, held)


_PARTS = '[{"at": "00:00:04", "topic": "Harbor"}, {"at": "00:58:32", "topic": "Cranes"}]'


def test_the_several_calls_verdict_reads_its_cut_points() -> None:
    assert _verdict(f"{_SPLIT_TAG}\n{_PARTS}") == [{"at": "00:00:04", "topic": "Harbor"}, {"at": "00:58:32", "topic": "Cranes"}]


def test_minutes_are_no_verdict() -> None:
    assert _verdict(_EMPTY) is None


@pytest.mark.parametrize(
    "rest", ["not json", "[]", '[{"at": "00:00:04", "topic": "Harbor"}]', '[{"at": 4, "topic": "x"}, {"at": "1", "topic": "y"}]']
)
def test_a_verdict_without_two_usable_parts_is_refused_not_guessed(rest: str) -> None:
    with pytest.raises(InvalidArgumentError):
        _verdict(f"{_SPLIT_TAG}\n{rest}")


@pytest.mark.parametrize("decision", ["one_call", "split"])
def test_the_model_is_offered_the_verdict_until_the_owner_decided(decision: str) -> None:
    ctx, held = _call({"t.md": "[00:04] me: hi"}, {"t.md": "2026-03-13T10:00:00Z"})
    assert _SPLIT_TAG in _prompt(ctx, held)
    held.fields["split_decision"] = decision
    assert _SPLIT_TAG not in _prompt(ctx, held)


def test_a_shortlist_adds_its_candidates_and_schema_to_the_prompt_and_no_shortlist_adds_nothing() -> None:
    ctx, held = _call({"a.md": "[00:01] me: hi"}, {"a.md": "2026-03-13T10:00:00Z"})
    plain = _prompt(ctx, held)
    listed = _prompt(ctx, held, [Entry("project/acme", "Acme harbor", "Berth the cranes."), Entry("project/berth", "Acme berth", "")])
    assert "ATTRIBUTION" not in plain
    assert "- project/acme: Acme harbor: Berth the cranes.\n- project/berth: Acme berth\n" in listed
    assert '{"pick": "none"}' in listed
    assert _MODEL == "claude-sonnet-5-5"  # the minutes call, shortlist included, is pinned
