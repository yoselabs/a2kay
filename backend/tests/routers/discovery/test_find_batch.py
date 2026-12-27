"""``find(queries=…)`` (ADR 0071): the plan of its questions, and that a question ranks as a find of its own."""

from __future__ import annotations

import asyncio
import contextlib
import inspect
import itertools
from typing import TYPE_CHECKING

import pytest

from a2kay.core.typed_errors import InvalidArgumentError
from a2kay.routers import find_batch
from a2kay.routers.find_batch import MAX_QUESTIONS, _Question, plan
from a2kay.routers.graph import GraphRouter
from a2kay.wire.models import FindBatchResult, FindPage, ItemRefusal, Sensitive
from tests._helpers import as_sent, as_str, run
from tests._vault import init_and_build

if TYPE_CHECKING:
    from pathlib import Path


@pytest.mark.parametrize(
    ("queries", "defaults", "argument"),
    [
        ([], {}, "queries"),
        ([{"text": "a"}] * (MAX_QUESTIONS + 1), {}, "queries"),
        ([{"text": "a"}], {"text": "b"}, "text"),
        ([{"text": "a"}], {"cursor": "x"}, "cursor"),
        ([{"text": "a"}], {"text": ""}, "text"),
        ([{"text": "a"}], {"text": []}, "text"),
        ([{"text": "a"}], {"cursor": ""}, "cursor"),
        ([{"text": "a"}], {"colour": "red"}, "colour"),
    ],
    ids=[
        "no questions",
        "too many",
        "text beside",
        "cursor beside",
        "empty text beside",
        "empty list beside",
        "empty cursor beside",
        "a default no question takes",
    ],
)
def test_a_call_wide_fault_refuses_the_whole_call(queries: list[object], defaults: dict[str, object], argument: str) -> None:
    with pytest.raises(InvalidArgumentError) as refused:
        plan(queries, defaults)
    assert as_str(refused.value.details["argument"]).endswith(argument)


@pytest.mark.parametrize(
    ("question", "message"),
    [
        ({"limit": 3}, "find(type=...)"),
        ({"text": []}, "queries[0] has no text"),
        ({"text": ""}, "queries[0] has no text"),
        ({"text": "a", "colour": "red"}, "queries[0].colour is not an argument an item takes"),
        ({"text": "a", "limit": "many"}, "queries[0].limit"),
        (7, "queries[0] is not text or an object"),
        (["a", "b"], "queries[0] is not text or an object"),
        (None, "queries[0] is not text or an object"),
    ],
    ids=[
        "no text and no filter",
        "an empty list",
        "an empty string",
        "unknown argument",
        "wrong type",
        "not an object",
        "a nested list",
        "null",
    ],
)
def test_a_fault_in_one_question_refuses_that_question(question: object, message: str) -> None:
    (ask,) = plan([question], {})
    assert ask.refusal is not None
    assert message in str(ask.refusal)


@pytest.mark.parametrize(
    "question",
    [
        {"type": "project", "limit": 3},
        {"parent": "project/7"},
        {"backlinks_of": "project/7"},
        {"outgoing_of": "project/7"},
        {"where": {"status": "live"}},
    ],
    ids=["type", "parent", "backlinks_of", "outgoing_of", "where"],
)
def test_a_question_with_a_filter_and_no_text_is_a_listing(question: dict[str, object]) -> None:
    (ask,) = plan([question], {})
    assert ask.refusal is None
    assert "text" not in ask.args
    assert ask.args["rows"] == "compact"


def test_a_filter_beside_queries_makes_a_text_free_question_a_listing() -> None:
    (ask,) = plan([{"limit": 3}], {"type": "project"})
    assert ask.refusal is None


def test_a_filter_does_not_excuse_a_text_that_is_given_and_empty() -> None:
    (ask,) = plan([{"type": "project", "text": ""}], {})
    assert ask.refusal is not None


def test_a_plain_string_is_a_question_with_that_text() -> None:
    (ask,) = plan(["tide tables"], {"limit": 2})
    assert ask.refusal is None
    assert ask.args["text"] == "tide tables"
    assert ask.args["limit"] == 2
    assert ask.args["rows"] == "compact"


def test_an_empty_plain_string_is_refused_as_a_question_without_text() -> None:
    (ask,) = plan([""], {})
    assert ask.refusal is not None
    assert "queries[0] has no text" in str(ask.refusal)


def test_a_questions_own_values_win_and_rows_are_compact_unless_said() -> None:
    first, second, third = plan(
        [{"text": "a"}, {"text": "b", "limit": 3, "rows": "full"}, {"text": "c", "type": None}], {"limit": 1, "type": "note"}
    )
    assert (first.args["limit"], first.args["rows"], first.args["type_"]) == (1, "compact", "note")
    assert (second.args["limit"], second.args["rows"]) == (3, "full")
    assert third.args["type_"] is None


def test_a_null_rows_in_a_question_means_compact_not_the_calls_default() -> None:
    (ask,) = plan([{"text": "a", "rows": None}], {"rows": "full"})
    assert ask.args["rows"] == "compact"


_VAULT = {
    "Harbor migration": "The tide tables lag a week behind the harbor.",
    "Quay repairs": "Fix the budget for the quay before winter.",
    "Berth survey": "The berth survey found loose planks near the tide gauge.",
    "Crane audit": "The crane audit needs a budget.",
}
_QUESTIONS = ["tide tables", "quay budget", "which berth had loose planks", "crane", "volcano"]


def test_every_question_ranks_as_the_find_of_its_own(tmp_path: Path) -> None:
    """Rows, total and semantic flag of question n are a single find's, whatever else the call asks."""
    c = init_and_build("kay-demo", vault_root=tmp_path / "vault", config_root=tmp_path / "config")
    for title, body in _VAULT.items():
        run(c.entity_router.create(type_="project", title=title, body=f"## Notes\n{body}\n"))
    run(c.retrieval.ensure_search(c.write_scope.guard))
    asked: list[dict[str, object] | str] = [{"text": q} for q in _QUESTIONS]
    batch = run(c.graph_router.query(queries=asked))
    assert isinstance(batch, FindBatchResult)
    for question, answer in zip(_QUESTIONS, batch.results, strict=True):
        single = run(c.graph_router.query(text=question, rows="compact"))
        assert isinstance(answer, FindPage)
        assert answer == single
    assert [a.total for a in batch.results if isinstance(a, FindPage)][-1] == 0


def test_a_question_that_fails_in_the_pipeline_refuses_only_itself(tmp_path: Path) -> None:
    c = init_and_build("kay-demo", vault_root=tmp_path / "vault", config_root=tmp_path / "config")
    run(c.entity_router.create(type_="project", title="Harbor migration", body="## Notes\nTide tables.\n"))
    run(c.retrieval.ensure_search(c.write_scope.guard))
    batch = run(c.graph_router.query(queries=[{"text": "tide"}, {"text": "tide", "type": "no_such_kind"}, {"text": "tide"}]))
    assert isinstance(batch, FindBatchResult)
    first, refused, last = batch.results
    assert isinstance(refused, ItemRefusal)
    assert refused.code == "unknown_type"
    assert first == last


def test_the_loop_gets_a_turn_between_questions(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Event-staged: a ticker task counts its turns; a question that never awaits must still be followed by one."""
    c = init_and_build("kay-demo", vault_root=tmp_path / "vault", config_root=tmp_path / "config")
    turns = 0
    seen: list[int] = []

    async def question(**_: object) -> FindPage:
        seen.append(turns)  # no await in here: a whole-word question runs inline on the loop
        return FindPage(items=[], total=0)

    async def ticker() -> None:
        nonlocal turns
        while True:
            turns += 1
            await asyncio.sleep(0)

    async def scenario() -> None:
        tick = asyncio.create_task(ticker())
        await c.graph_router._ask_each([{"text": "a"}] * 4, {})
        tick.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await tick

    monkeypatch.setattr(c.graph_router, "query", question)
    asyncio.run(scenario())
    assert len(seen) == 4
    assert all(later > earlier for earlier, later in itertools.pairwise(seen))


def test_the_verb_the_plan_and_the_defaults_name_the_same_arguments(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The verb's signature, a question's fields and the defaults the verb sends beside `queries` stay in step."""
    c = init_and_build("kay-demo", vault_root=tmp_path / "vault", config_root=tmp_path / "config")
    verb = {n for n in inspect.signature(GraphRouter.query).parameters if n not in {"self", "queries"}}
    assert verb == set(_Question.model_fields)
    sent: dict[str, object] = {}

    def capture(queries: object, defaults: dict[str, object]) -> list[object]:
        sent.update(defaults)
        return []

    monkeypatch.setattr(find_batch, "plan", capture)
    everything: dict[str, object] = {"text": "t", "type_": "project", "parent": "p", "backlinks_of": "b", "outgoing_of": "o", "edge": "e"}
    everything |= {"where": {"a": 1}, "aspect": "x", "order": "y", "counts": ["c"], "fields": ["f"], "limit": 1, "cursor": "k"}
    everything |= {"transitive": False, "sensitive": Sensitive(level="private", reason="r"), "rows": "full"}
    assert set(everything) == verb
    run(as_sent(c.graph_router.query, queries=[{"text": "a"}], **everything))
    aliases = {(f.alias or n) for n, f in _Question.model_fields.items()}
    assert set(sent) == aliases


def test_a_refusal_from_the_search_itself_names_its_question(tmp_path: Path) -> None:
    """The same rule as a read batch: a question's own refusal says ``queries[1].limit``, not ``limit``."""
    c = init_and_build("kay-demo", vault_root=tmp_path / "vault", config_root=tmp_path / "config")
    batch = run(c.graph_router.query(queries=["harbor", {"text": "tide", "limit": -1}]))
    refused = batch.results[1]
    assert isinstance(refused, ItemRefusal)
    assert (refused.details or {})["argument"] == "queries[1].limit"
