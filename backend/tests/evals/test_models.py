"""The models eval stays runnable: its checks import against a2kay, and its report says what failed.

The checks themselves (`src/evals/models/checks.py`, `just eval models`) load real weights and are
never part of `just check` (ADR 0067). This runs none of them.
"""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

from evals.models import checks
from evals.models.__main__ import Check, against_baseline, write_report

if TYPE_CHECKING:
    from pathlib import Path


def test_the_checks_import_and_are_collected_by_name() -> None:
    names = [n for n in vars(checks) if n.startswith("test_")]
    assert "test_a_real_pull_leaves_both_models_loadable_offline_at_their_pins" in names
    assert "test_the_reranker_puts_the_answering_passage_first_in_english_and_russian" in names
    assert "test_the_first_stage_puts_the_answering_passage_first_in_english_and_russian" in names
    assert len(names) == 9


def test_the_report_names_each_check_and_the_ones_that_did_not_pass(tmp_path: Path) -> None:
    results = [Check("test_a", "passed", 1.25), Check("test_b", "failed", 0.5)]
    json_path, md_path = write_report(results, tmp_path / "out")
    data = json.loads(json_path.read_text(encoding="utf-8"))
    assert (data["passed"], data["total"]) == (1, 2)
    assert [c["id"] for c in data["checks"]] == ["test_a", "test_b"]
    assert "| test_b | failed | 0.5 |" in md_path.read_text(encoding="utf-8")
    assert against_baseline(results).endswith("1 of 2 did not: test_b")
    assert against_baseline(results[:1]).endswith("all 1 pass")
    assert against_baseline([]).endswith("no check ran")
