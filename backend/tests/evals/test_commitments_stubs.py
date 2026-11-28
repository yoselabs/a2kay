"""The shipped gold and the stubs: the harness runs offline and the scorer can tell a wrong filer (a2kay-ptj9.17)."""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

from evals.commitments.__main__ import GOLD, below, main
from evals.commitments.gold import load_gold
from evals.commitments.score import FIELDS, score
from evals.commitments.stubs import STUBS

if TYPE_CHECKING:
    from pathlib import Path

    import pytest


def test_gold_covers_every_kind_of_item() -> None:
    gold = load_gold(GOLD)
    tasks = gold.tasks
    assert len(gold.calls) >= 10
    assert {t.firmness for t in tasks} == {"unaccepted", "hedged", "firm"}
    assert any(t.due_approximate for t in tasks)
    assert any(len(t.calls) > 1 for t in tasks)  # restatements across calls
    assert any(t.assignee is None and t.firmness == "firm" for t in tasks)  # an unmatched speaker
    assert any(t.project is None for t in tasks)
    assert any(t.due is None for t in tasks)
    assert any(o.startswith("org/") for t in tasks for o in t.owed_to)
    assert any(None in c.speakers.values() for c in gold.calls.values())


def test_gold_uses_only_fictional_names() -> None:
    allowed = {"robin-vale", "ada-example", "mina-quill", "tobias-marsh", "lena-orchard", "acme", "fabrikam"}
    allowed |= {"acme-portal", "fabrikam-migration", "internal-ops"}
    text = "".join(p.read_text() for p in GOLD.rglob("*.yml"))
    assert set(re.findall(r"(?:person|org|project)/([\w-]+)", text)) <= allowed


def test_oracle_scores_one_on_every_field() -> None:
    gold = load_gold(GOLD)
    rows = score(gold, STUBS["oracle"](gold))
    assert [r.field for r in rows] == ["task", *FIELDS]
    assert below(rows, 1.0) == []


def test_deliberately_wrong_stub_scores_below_the_bar() -> None:
    gold = load_gold(GOLD)
    rows = score(gold, STUBS["wrong"](gold))
    field_rows = [r for r in rows if r.field != "task"]
    assert all((r.recall or 0.0) < 0.5 for r in field_rows)
    assert all((r.precision or 0.0) < 0.5 for r in field_rows)


def test_main_reports_a_row_per_field_and_exits_by_the_bar(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["--stub", "oracle", "--min", "0.9", "--out-dir", str(tmp_path)]) == 0
    out = capsys.readouterr().out
    assert all(f"| {field} |" in out for field in FIELDS)
    assert (tmp_path / "report.md").exists()
    assert main(["--stub", "wrong", "--min", "0.5"]) == 1
