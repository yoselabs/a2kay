"""The real read-the-call job as a filer, with its model faked (a2kay-ptj9.17). No model is called."""

from __future__ import annotations

from evals.commitments.__main__ import GOLD
from evals.commitments.gold import load_gold
from evals.commitments.score import score
from evals.commitments.stubs import STUBS


def test_the_job_files_every_gold_task_once_with_its_rule_fields() -> None:
    gold = load_gold(GOLD)
    rows = {r.field: r for r in score(gold, STUBS["job"](gold))}
    # what the job decides by rule from a perfect reading: who, how firm, which project, one task per commitment
    for field in ("task", "assignee", "firmness", "project", "dedupe"):
        assert (rows[field].recall, rows[field].precision) == (1.0, 1.0), field
    # the job misses some dates and organisations (listed in src/evals/commitments/README.md): the score must see them
    assert rows["due"].recall is not None
    assert rows["due"].recall < 1.0
    assert rows["owed_to"].recall is not None
    assert rows["owed_to"].recall < 1.0


def test_a_model_that_hears_nothing_files_nothing() -> None:
    gold = load_gold(GOLD)
    rows = {r.field: r for r in score(gold, STUBS["job-blank"](gold))}
    assert rows["task"].recall == 0.0
    assert rows["task"].precision is None
