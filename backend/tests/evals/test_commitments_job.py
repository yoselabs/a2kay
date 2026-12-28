from __future__ import annotations

from evals.commitments.__main__ import GOLD
from evals.commitments.gold import load_gold
from evals.commitments.score import score
from evals.commitments.stubs import STUBS


def test_the_job_files_every_gold_task_once_with_its_rule_fields() -> None:
    gold = load_gold(GOLD)
    rows = {r.field: r for r in score(gold, STUBS["job"](gold))}
    for field in ("task", "assignee", "firmness", "project", "dedupe"):
        assert (rows[field].recall, rows[field].precision) == (1.0, 1.0), field
    assert rows["due"].recall is not None
    assert rows["due"].recall < 1.0
    assert rows["owed_to"].recall is not None
    assert rows["owed_to"].recall < 1.0


def test_a_model_that_hears_nothing_files_nothing() -> None:
    gold = load_gold(GOLD)
    rows = {r.field: r for r in score(gold, STUBS["job-blank"](gold))}
    assert rows["task"].recall == 0.0
    assert rows["task"].precision is None
