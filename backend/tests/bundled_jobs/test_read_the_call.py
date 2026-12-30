from __future__ import annotations

from typing import override
from unittest.mock import Mock

import pytest

from a2kay.bundled_jobs.read_the_call import _EXTRACT, file_task, merge_saying, run
from a2kay.core.calls.call_commitments import Candidate
from a2kay.core.typed_errors import ValidationFailedError, VersionConflictError
from a2kay.jobsdk.ctx import GraphFacadeLike
from a2kay.wire.models import CreateResult, EntityMeta, EntityRead, EntityRow, FindPage, WriteResult
from tests._helpers import FakeCtxBase


def test_a_doubtful_line_is_left_out_not_included() -> None:
    assert "when unclear whether something is an action item, include it" not in _EXTRACT
    assert "when in doubt about an idea, leave it out" in _EXTRACT.lower()


@pytest.mark.parametrize("since", [None, "2026-02-01"])
def test_sweep_includes_all_ages_unless_since_is_given(since: str | None) -> None:
    class Ctx(FakeCtxBase):
        @override
        def read(self, **kwargs: object) -> EntityRead:
            return EntityRead(ref=str(kwargs["ref"]), type="conversation", id="demo", title="Demo")

    ctx = Ctx()
    ctx.graph = Mock(spec=GraphFacadeLike)

    def query(**kwargs: object) -> FindPage:
        if kwargs.get("type_") != "conversation":
            return FindPage(items=[])
        assert kwargs["order"] == "when"
        return FindPage(
            items=[
                EntityRow(ref="conversation/old", fields={"started_at": "2020-01-01T00:00:00Z"}),
                EntityRow(ref="conversation/new", fields={"started_at": "2026-02-02T00:00:00Z"}),
            ]
        )

    ctx.graph.query = Mock(side_effect=query)
    result = run(ctx, {"since": since})
    expected = ["conversation/old", "conversation/new"] if since is None else ["conversation/new"]
    assert result["results"] == [{"ref": ref, "outcome": "skipped", "reason": "no transcript yet"} for ref in expected]


def test_ideas_and_comments_on_a_document_are_not_commitments() -> None:
    text = _EXTRACT.lower()
    assert "suggestion" in text
    assert "comment on a document" in text


def test_one_piece_of_work_is_one_commitment() -> None:
    text = _EXTRACT.lower()
    assert "once" in text
    assert "steps of one job" in text


def test_unaccepted_means_asked_and_unanswered() -> None:
    assert "unaccepted" in _EXTRACT
    assert "asked of someone" in _EXTRACT


def test_a_small_spoken_aside_is_a_commitment() -> None:
    text = _EXTRACT.lower()
    assert "let me check" in text
    assert "however small" in text


def test_steps_of_one_job_make_one_commitment_never_none() -> None:
    assert "never none" in _EXTRACT.lower()


@pytest.mark.parametrize("already_added", [False, True])
@pytest.mark.parametrize("conflicts", [1, 2, 3])
def test_a_merge_reapplies_to_the_edited_task_without_duplicating_its_excerpt(already_added: bool, conflicts: int) -> None:
    cand = Candidate.from_payload(
        {"conversation": "conversation/demo", "title": "Send the report", "quote": "I will send it.", "firmness": "firm"}
    )
    excerpt = {"record": cand.conversation, "at": cand.at, "quote": cand.quote}
    prior = {"record": "conversation/earlier", "at": "00:04", "quote": "Check the tide."}
    held = EntityRead(ref="task/demo", type="task", id="demo", title="Send the report", meta=EntityMeta(version="v1"))
    fresh = held.model_copy(deep=True)
    fresh.meta.version = "v2"
    fresh.body = "Owner's edit."
    fresh.fields = {"excerpts": [prior, excerpt] if already_added else [prior], "derived_from": [cand.conversation]}

    class Ctx(FakeCtxBase):
        writes = 0

        @override
        def read(self, **kwargs: object) -> EntityRead:
            return held if self.writes == 0 else fresh

        @override
        def update(self, **kwargs: object) -> WriteResult:
            self.writes += 1
            if self.writes <= conflicts:
                msg = "edited meanwhile"
                raise VersionConflictError(msg)
            assert kwargs == {"ref": held.ref, "version": "v2", "fields": {"excerpts": [prior, excerpt]}}
            return WriteResult(ref=held.ref, version="v3")

    ctx = Ctx()
    if conflicts == 3 and not already_added:
        with pytest.raises(VersionConflictError):
            merge_saying(ctx, held.ref, cand)
    else:
        merge_saying(ctx, held.ref, cand)
    assert ctx.writes == (1 if already_added else min(conflicts + 1, 3))
    assert fresh.body == "Owner's edit."


@pytest.mark.parametrize(("similar", "distinct"), [((), False), (("task/1",), False), ((), True)])
@pytest.mark.parametrize("collisions", [1, 2])
def test_title_collisions_preserve_distinct_sayings(similar: tuple[str, ...], distinct: bool, collisions: int) -> None:
    cand = Candidate.from_payload(
        {"conversation": "conversation/demo", "title": "Send plan", "quote": "I will send it.", "at": "00:12", "firmness": "firm"}
    )

    class Ctx(FakeCtxBase):
        titles: list[object]

        def __init__(self) -> None:
            self.titles = []

        @override
        def create(self, **kwargs: object) -> CreateResult:
            self.titles.append(kwargs["title"])
            assert kwargs["fields"] == cand.task_fields()
            if len(self.titles) <= collisions:
                msg = "title already taken"
                raise ValidationFailedError(msg, details={"findings": [{"check": "duplicate_entity", "field": "title"}]})
            return CreateResult(ref="task/new", version="v1")

    ctx = Ctx()
    result = file_task(ctx, cand, similar, distinct=distinct)
    retry = bool(similar) or distinct
    assert result == ("task/new" if retry and collisions == 1 else None)
    assert ctx.titles == ([cand.title, "Send plan (conversation/demo at 00:12)"] if retry else [cand.title])
