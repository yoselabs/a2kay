"""``find(queries=…)`` (ADR 0071): the plan of its questions, and that a question ranks as a find of its own."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import pytest

from a2kay.core.typed_errors import InvalidArgumentError
from a2kay.routers.find_batch import MAX_QUESTIONS, plan
from a2kay.wire.models import FindBatchResult, FindPage, ItemRefusal
from tests._helpers import run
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
        ([{"text": "a"}], {"colour": "red"}, "colour"),
    ],
    ids=["no questions", "too many", "text beside", "cursor beside", "a default no question takes"],
)
def test_a_call_wide_fault_refuses_the_whole_call(queries: list[Any], defaults: dict[str, Any], argument: str) -> None:
    with pytest.raises(InvalidArgumentError) as refused:
        plan(queries, defaults)
    assert refused.value.details["argument"].endswith(argument)


@pytest.mark.parametrize(
    ("question", "message"),
    [
        ({"type": "project"}, "queries[0] has no text"),
        ({"text": "a", "colour": "red"}, "queries[0].colour is not an argument an item takes"),
        ({"text": "a", "limit": "many"}, "queries[0].limit"),
        ("a", "queries[0] is not an object"),
    ],
    ids=["no text", "unknown argument", "wrong type", "not an object"],
)
def test_a_fault_in_one_question_refuses_that_question(question: Any, message: str) -> None:
    (ask,) = plan([question], {})
    assert ask.refusal is not None
    assert message in str(ask.refusal)


def test_a_questions_own_values_win_and_rows_are_compact_unless_said() -> None:
    first, second, third = plan(
        [{"text": "a"}, {"text": "b", "limit": 3, "rows": "full"}, {"text": "c", "type": None}], {"limit": 1, "type": "note"}
    )
    assert (first.args["limit"], first.args["rows"], first.args["type_"]) == (1, "compact", "note")
    assert (second.args["limit"], second.args["rows"]) == (3, "full")
    assert third.args["type_"] is None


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
    batch = run(c.graph_router.query(queries=[{"text": q} for q in _QUESTIONS]))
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
