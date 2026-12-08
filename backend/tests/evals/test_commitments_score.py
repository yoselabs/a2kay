"""The commitments scorer, on a tiny hand-made gold (a2kay-ptj9.17). Written before the calls."""

from __future__ import annotations

from typing import TYPE_CHECKING, Unpack

import pytest

from evals.commitments.gold import load_gold
from evals.commitments.score import FIELDS, FiledTask, score

if TYPE_CHECKING:
    from pathlib import Path

CALL_A = """\
id: call-a
date: 2026-03-02
speakers: {Robin Vale: person/robin-vale, Ada Example: person/ada-example}
transcript: |
  Ada Example: I'll send the figures by Friday.
  Robin Vale: Thanks. I'll probably call Acme in March.
"""
CALL_B = """\
id: call-b
date: 2026-03-04
speakers: {Robin Vale: person/robin-vale, Ada Example: person/ada-example}
transcript: |
  Ada Example: The figures are still coming Friday.
"""
TASKS = """\
- id: t1
  assignee: person/ada-example
  owed_to: [person/robin-vale]
  firmness: firm
  due: 2026-03-06
  due_approximate: false
  project: project/acme-portal
  calls: [call-a, call-b]
  excerpts: ["I'll send the figures by Friday.", "The figures are still coming Friday."]
- id: t2
  assignee: person/robin-vale
  owed_to: [org/acme]
  firmness: hedged
  due: 2026-03-31
  due_approximate: true
  project: root
  calls: [call-a]
  excerpts: ["I'll probably call Acme in March."]
"""


def _task(**kw: Unpack[FiledTask]) -> FiledTask:
    return kw


PERFECT = [
    _task(
        assignee="person/ada-example",
        owed_to=["person/robin-vale"],
        firmness="firm",
        due="2026-03-06",
        due_approximate=False,
        project="project/acme-portal",
        derived_from=["call-a", "call-b"],
        excerpts=["I'll send the figures by Friday.", "The figures are still coming Friday."],
    ),
    _task(
        assignee="person/robin-vale",
        owed_to=["org/acme"],
        firmness="hedged",
        due="2026-03-15",  # same month as the gold period end: an approximate due matches by month
        due_approximate=True,
        project=None,  # the root: counted as unknown, like "root"
        derived_from=["call-a"],
        excerpts=["I'll probably call Acme in March."],
    ),
]


@pytest.fixture
def gold(tmp_path: Path):
    (tmp_path / "calls").mkdir()
    (tmp_path / "calls" / "a.yml").write_text(CALL_A)
    (tmp_path / "calls" / "b.yml").write_text(CALL_B)
    (tmp_path / "tasks.yml").write_text(TASKS)
    return load_gold(tmp_path)


def _rows(gold, predicted):
    return {r.field: r for r in score(gold, predicted)}


def test_one_row_per_field_and_task(gold) -> None:
    rows = score(gold, PERFECT)
    assert [r.field for r in rows] == ["task", *FIELDS]
    assert FIELDS == ("assignee", "owed_to", "firmness", "due", "due_approximate", "project", "dedupe")


def test_perfect_output_scores_one_everywhere(gold) -> None:
    for row in score(gold, PERFECT):
        assert (row.recall, row.precision) == (1.0, 1.0), row.field


def test_nothing_filed_has_zero_recall_and_no_precision(gold) -> None:
    rows = _rows(gold, [])
    assert rows["task"].recall == 0.0
    assert rows["task"].precision is None  # nothing predicted: precision is undefined, not 1


def test_wrong_assignee_hits_both_sides_of_that_field_only(gold) -> None:
    bad = [{**PERFECT[0], "assignee": "person/robin-vale"}, PERFECT[1]]
    rows = _rows(gold, bad)
    assert (rows["assignee"].recall, rows["assignee"].precision) == (0.5, 0.5)
    assert rows["owed_to"].recall == 1.0


def test_unmatched_speaker_written_to_a_link_is_a_precision_miss(gold) -> None:
    # gold t2 has an assignee; make a variant where the gold has none via a spurious task instead
    spurious = _task(assignee="person/nobody", firmness="firm", due=None, due_approximate=False, project=None,
                     owed_to=[], derived_from=["call-a"], excerpts=["something never said"])  # fmt: skip
    rows = _rows(gold, [*PERFECT, spurious])
    assert rows["task"].precision == pytest.approx(2 / 3)
    assert rows["assignee"].precision == pytest.approx(2 / 3)  # a spurious task's value is a wrong value
    assert rows["assignee"].recall == 1.0


def test_root_and_none_and_empty_all_count_as_unknown_project(gold) -> None:
    for unknown in (None, "root", ""):
        bad = [PERFECT[0], {**PERFECT[1], "project": unknown}]
        assert _rows(gold, bad)["project"].recall == 1.0
    guessed = [PERFECT[0], {**PERFECT[1], "project": "project/acme-portal"}]
    rows = _rows(gold, guessed)
    assert rows["project"].precision == 0.5  # a guess where the gold is root is wrong
    assert rows["project"].recall == 1.0  # the only gold project was found


def test_due_exact_but_approximate_gold_matches_by_month(gold) -> None:
    off_month = [PERFECT[0], {**PERFECT[1], "due": "2026-04-15"}]
    assert _rows(gold, off_month)["due"].recall == 0.5
    wrong_day = [{**PERFECT[0], "due": "2026-03-07"}, PERFECT[1]]
    assert _rows(gold, wrong_day)["due"].recall == 0.5  # exact gold wants the exact day


def test_due_approximate_is_scored_on_the_flag_being_on(gold) -> None:
    off = [PERFECT[0], {**PERFECT[1], "due_approximate": False}]
    rows = _rows(gold, off)
    assert rows["due_approximate"].recall == 0.0
    assert rows["due_approximate"].precision is None  # no predicted flag at all


def test_firmness_is_compared_as_said(gold) -> None:
    bad = [PERFECT[0], {**PERFECT[1], "firmness": "firm"}]
    assert _rows(gold, bad)["firmness"].recall == 0.5


def test_a_restatement_filed_as_two_tasks_fails_dedupe(gold) -> None:
    split = [
        {**PERFECT[0], "derived_from": ["call-a"], "excerpts": ["I'll send the figures by Friday."]},
        {**PERFECT[0], "derived_from": ["call-b"], "excerpts": ["The figures are still coming Friday."]},
        PERFECT[1],
    ]
    rows = _rows(gold, split)
    assert rows["dedupe"].recall == 0.5  # t1 is not one task with both sources
    assert rows["dedupe"].precision == pytest.approx(1 / 3)
    assert rows["task"].recall == 1.0  # both gold tasks were found
    assert rows["task"].precision == 1.0  # each filed task is real, one was a duplicate: that is dedupe's miss


def test_missing_derived_from_source_fails_dedupe(gold) -> None:
    bad = [{**PERFECT[0], "derived_from": ["call-a"]}, PERFECT[1]]
    assert _rows(gold, bad)["dedupe"].recall == 0.5


def test_excerpts_match_ignoring_case_and_spacing(gold) -> None:
    loose = [{**PERFECT[0], "excerpts": ["  i'll   SEND the figures by friday"]}, PERFECT[1]]
    assert _rows(gold, loose)["task"].recall == 1.0


def test_load_gold_refuses_an_excerpt_not_in_its_call(tmp_path: Path) -> None:
    (tmp_path / "calls").mkdir()
    (tmp_path / "calls" / "a.yml").write_text(CALL_A)
    (tmp_path / "tasks.yml").write_text(
        TASKS.replace("call-a, call-b", "call-a").replace("The figures are still coming Friday.", "never said")
    )
    with pytest.raises(ValueError, match="never said"):
        load_gold(tmp_path)


def test_an_approximate_flag_on_an_exact_task_is_a_precision_miss(gold) -> None:
    flagged = [{**PERFECT[0], "due_approximate": True}, PERFECT[1]]
    rows = _rows(gold, flagged)
    assert rows["due_approximate"].precision == 0.5
    assert rows["due_approximate"].recall == 1.0
