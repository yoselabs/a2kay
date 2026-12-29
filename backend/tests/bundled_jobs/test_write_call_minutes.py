from __future__ import annotations

import hashlib
import json
from typing import TYPE_CHECKING, override

import pytest

from a2kay.bundled_jobs.write_call_minutes import (
    _SPLIT_TAG,
    _attribute,
    _candidates,
    _draft,
    _named,
    _prompt,
    _speakers,
    _verdict,
    _write,
)
from a2kay.core.calls.call_shortlist import Entry
from a2kay.core.typed_errors import InvalidArgumentError, VersionConflictError
from a2kay.services.llm.budget import BudgetedLLM, ModelAttempts
from a2kay.wire.models import AttachmentInfo, AttachmentResult, EntityMeta, EntityRead, WriteResult
from tests._helpers import FakeCtxBase

if TYPE_CHECKING:
    from pathlib import Path

_EMPTY = "## Summary\nA harbor call.\n\n## Decisions & agreements\n_(none)_\n\n## Key facts\n_(none)_\n"


@pytest.mark.parametrize(
    "text",
    [
        "Not minutes.",
        _EMPTY + "\n## Action items\n- [ ] (me) Send the tide report\n",
        _EMPTY.replace("## Key facts", "## Action items\n_(none)_\n\n## Key facts"),
        _EMPTY.replace("## Key facts\n_(none)_\n", ""),
        "```markdown\n" + _EMPTY + "```\n",
        _EMPTY.replace("## Key facts", "### Key facts"),
        _EMPTY.replace("A harbor call.", "See [[Missing harbor]]."),
        _EMPTY.replace("A harbor call.", "See [the plan](../missing.md)."),
    ],
)
def test_a_draft_must_have_exactly_three_sections_and_no_action_items_section(text: str) -> None:
    with pytest.raises(InvalidArgumentError):
        _draft(text)


def test_a_three_section_draft_is_kept_as_written() -> None:
    assert _draft(_EMPTY) == _EMPTY


class _Ctx(FakeCtxBase):
    def __init__(self, data: dict[str, bytes]) -> None:
        self.data = data

    @override
    def attachment(self, *, ref: str, name: str | None = None) -> AttachmentResult:
        assert name is not None
        return AttachmentResult(ref=ref, name=name, bytes=self.data[name])


def _call(texts: dict[str, str], produced_at: dict[str, str]) -> tuple[_Ctx, EntityRead]:
    data = {name: text.encode() for name, text in texts.items()}
    attachments = [
        AttachmentInfo(name=name, media_type="text/markdown", size=len(raw), role="transcript", sha256=hashlib.sha256(raw).hexdigest())
        for name, raw in data.items()
    ]
    records = [{"file": name, "kind": "transcript", "produced_at": at} for name, at in produced_at.items()]
    held = EntityRead(
        ref="conversation/2026-03-13_09-38-42Z",
        type="conversation",
        id="2026-03-13_09-38-42Z",
        title="Call",
        body="",
        fields={"records": records, "speakers": []},
        meta=EntityMeta(version="v1", attachments=attachments),
    )
    return _Ctx(data), held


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


def test_the_prompt_asks_for_no_action_items_section() -> None:
    ctx, held = _call({"a.md": "words"}, {})
    prompt = _prompt(ctx, held)
    assert "Action items" not in prompt
    assert "- [ ]" not in prompt
    assert "Decisions & agreements" in prompt


def test_a_long_call_within_the_bound_is_sent_whole() -> None:
    ctx, held = _call({"a.v3.md": "x" * 150_000}, {})
    assert _sent(_prompt(ctx, held)) == ["x" * 150_000]


def test_a_call_over_the_bound_is_refused_not_truncated() -> None:
    ctx, held = _call({"a.v3.md": "x" * 260_000}, {})
    with pytest.raises(InvalidArgumentError, match="prompt bound"):
        _prompt(ctx, held)


_PARTS = '[{"at": "00:00:04", "topic": "Harbor"}, {"at": "00:58:32", "topic": "Cranes"}]'


def test_the_several_calls_verdict_reads_its_cut_points() -> None:
    assert _verdict(f"{_SPLIT_TAG}\n{_PARTS}") == [{"at": "00:00:04", "topic": "Harbor"}, {"at": "00:58:32", "topic": "Cranes"}]


_CUTS = [{"at": "00:00:04", "topic": "Harbor"}, {"at": "00:20:52", "topic": "Cranes"}]


@pytest.mark.parametrize(
    ("calendar", "expected"),
    [
        (
            [("Zenith sync", -583.0, 1217.0), ("KZ sync", -2383.0, 317.0), ("AI Topic", 1217.0, 3017.0)],
            [("Zenith sync", "calendar"), ("AI Topic", "calendar")],
        ),
        ([], [("Harbor", "content"), ("Cranes", "content")]),
        ([("Zenith sync", -583.0, 1217.0)], [("Zenith sync", "calendar"), ("Cranes", "content")]),
        ([("Before", -100.0, 0.0)], [("Harbor", "content"), ("Cranes", "content")]),
        ([("A", 0.0, 626.0), ("B", 626.0, 1252.0)], [("Harbor", "content"), ("Cranes", "content")]),
    ],
)
def test_a_part_is_named_by_the_calendar_event_over_it_else_by_content(
    calendar: list[tuple[str, float, float]], expected: list[tuple[str, str]]
) -> None:
    named = _named(_CUTS, tuple(calendar), duration=3256)
    assert [(p["title"], p["named_by"]) for p in named] == expected
    assert [p["at"] for p in named] == ["00:00:04", "00:20:52"]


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


def test_a_candidate_belongs_to_the_part_that_first_names_it() -> None:
    rows = [
        {"target": {"ref": "project/1", "title": "Crane"}, "first_at": 100, "status": "auto"},
        {"target": {"ref": "org/2", "title": "Acme"}, "first_at": 2000, "status": "proposed"},
        {"target": "project/3", "status": "proposed"},
    ]
    assert _candidates(rows, 0.0, 1000.0) == ["Crane (auto)"]
    assert _candidates(rows, 1000.0, float("inf")) == ["Acme (proposed)"]


def test_the_speakers_of_each_part_are_those_who_speak_inside_it() -> None:
    text = "---\nkind: call\n---\n[00:04] me: Hi.\n[00:30] S1: Hello.\n[20:52] S2: New call.\n"
    assert _speakers(text, _CUTS) == [["S1", "me"], ["S2"]]
    assert _speakers("no turns at all", _CUTS) == [[], []]


def test_a_shortlist_adds_its_candidates_and_schema_to_the_prompt_and_no_shortlist_adds_nothing() -> None:
    ctx, held = _call({"a.md": "[00:01] me: hi"}, {"a.md": "2026-03-13T10:00:00Z"})
    plain = _prompt(ctx, held)
    listed = _prompt(ctx, held, [Entry("project/acme", "Acme harbor", "Berth the cranes."), Entry("project/berth", "Acme berth", "")])
    assert "ATTRIBUTION" not in plain
    assert "- project/acme: Acme harbor: Berth the cranes.\n- project/berth: Acme berth\n" in listed
    assert '{"pick": "none"}' in listed


@pytest.mark.parametrize("changed", ["name", "sha256", "minutes", "conflicts"])
def test_minutes_recheck_the_source_and_pending_state_and_bound_conflicts(tmp_path: Path, changed: str) -> None:
    source, held = _call({"call.md": "[00:04] me: Check the tide."}, {})
    held.fields["minutes"] = "pending"
    fresh = held.model_copy(deep=True)
    fresh.meta.version = "v2"
    if changed in {"name", "sha256"}:
        setattr(fresh.meta.attachments[0], changed, "changed")
    elif changed == "minutes":
        fresh.fields["minutes"] = None

    class Model:
        name = "demo"
        calls = 0

        def available(self) -> bool:
            return True

        def complete(self, prompt: str, *, model: str | None = None) -> str:
            assert model == "claude-sonnet-5-5"
            self.calls += 1
            return _EMPTY

    class Ctx(_Ctx):
        writes = 0

        @override
        def read(self, **kwargs: object) -> EntityRead:
            return held if self.writes == 0 else fresh

        @override
        def update(self, **kwargs: object) -> WriteResult:
            self.writes += 1
            msg = "edited meanwhile"
            raise VersionConflictError(msg)

    ctx = Ctx(source.data)
    provider = Model()
    ctx.llm = BudgetedLLM(provider, job="write-call-minutes", limit=1, attempts=ModelAttempts(tmp_path / "runs.sqlite"))
    if changed == "minutes":
        assert _write(ctx, held.ref, 1, list) == "unchanged"
    else:
        with pytest.raises(VersionConflictError, match="edited meanwhile"):
            _write(ctx, held.ref, 1, list)
        assert fresh.fields["minutes"] == "pending"
    assert ctx.writes == (3 if changed == "conflicts" else 1)
    assert provider.calls == 1
    assert fresh.body == ""


@pytest.mark.parametrize("pending", [False, True])
def test_attribution_uses_current_links_and_rows_and_only_pending_records(pending: bool) -> None:
    _, held = _call({"call.md": "words"}, {})
    held.fields = {
        "attribution": "pending" if pending else None,
        "projects": [{"ref": "project/linked"}],
        "attributions": [{"target": "project/rejected", "method": "model", "status": "rejected", "run": "old"}],
    }
    fields, add = _attribute(held, ["project/linked", "project/rejected", "project/new"], "new")
    if pending:
        assert add == {"projects": ["project/new"]}
        assert fields["attributions"] == [
            {"target": "project/rejected", "method": "model", "status": "rejected", "run": "old"},
            {"target": "project/new", "method": "model", "status": "auto", "run": "new"},
        ]
    else:
        assert fields == add == {}
