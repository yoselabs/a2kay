"""The question/answer round trip of ``a2kay migrate`` (``a2kay_migrations/questions.py``, ADR 0084)."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from ruamel.yaml import YAML

from a2kay_migrations.questions import Inquiry, Question, load_answers

if TYPE_CHECKING:
    from pathlib import Path

_Q = Question("stage-name:harbor:Launch", "project/harbor", "which?", ("create", "drop"))


def test_a_question_without_an_answer_is_recorded_and_returns_none() -> None:
    inquiry = Inquiry()
    assert inquiry.ask(_Q) is None
    assert inquiry.open == [_Q]


def test_an_allowed_answer_is_returned_and_records_nothing() -> None:
    inquiry = Inquiry({_Q.id: "drop"})
    assert inquiry.ask(_Q) == "drop"
    assert inquiry.open == []


def test_a_free_text_answer_needs_the_check_to_accept_it() -> None:
    free = Question("d", "stage/1", "dates?", format="YYYY")
    assert Inquiry({"d": "2026"}).ask(free, lambda a: a == "2026") == "2026"
    refused = Inquiry({"d": "x"})
    assert refused.ask(free, lambda a: a == "2026") is None
    assert "'x' is not allowed" in refused.open[0].ask


def test_an_answer_no_question_took_is_reported_unused() -> None:
    inquiry = Inquiry({_Q.id: "drop", "typo": "x"})
    inquiry.ask(_Q)
    assert inquiry.unused() == ["typo"]


def test_the_printed_questions_come_back_as_answers(tmp_path: Path) -> None:
    inquiry = Inquiry()
    inquiry.ask(_Q)
    printed = YAML().load(inquiry.render())
    assert printed["questions"][0]["id"] == _Q.id
    assert list(printed["questions"][0]) == ["id", "ref", "ask", "options", "answer"]
    printed["questions"][0]["answer"] = "create"
    file = tmp_path / "answers.yml"
    with file.open("w", encoding="utf-8") as out:
        YAML().dump(printed, out)
    assert load_answers(file) == {_Q.id: "create"}


def test_a_blank_answer_is_no_answer_and_a_mapping_is_read_as_it_is(tmp_path: Path) -> None:
    blank = tmp_path / "blank.yml"
    blank.write_text("questions:\n  - {id: a, answer: null}\n  - {id: b, answer: drop}\n", encoding="utf-8")
    assert load_answers(blank) == {"b": "drop"}
    mapping = tmp_path / "map.yml"
    mapping.write_text("a: create\nb:\n", encoding="utf-8")
    assert load_answers(mapping) == {"a": "create"}


@pytest.mark.parametrize("text", ["- just text\n", "[unclosed\n", "42\n"])
def test_an_unreadable_answers_file_stops_the_run_naming_it(tmp_path: Path, text: str) -> None:
    file = tmp_path / "bad.yml"
    file.write_text(text, encoding="utf-8")
    with pytest.raises(SystemExit, match="answers file"):
        load_answers(file)
