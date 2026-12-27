"""The rerank eval stays runnable: its baseline, its candidates, and its bare run without score files.

The eval itself (`src/evals/rerank/`) loads real rerankers in their own venvs and is never part of
`just check` (ADR 0067). Nothing here loads a model.
"""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

from evals.rerank.__main__ import BASELINE, _found, _spearman, main
from evals.rerank.backends import CANDIDATES

if TYPE_CHECKING:
    from pathlib import Path

    import pytest


def test_the_baseline_names_every_candidate_and_torch_agrees_with_itself() -> None:
    quality = json.loads(BASELINE.read_text(encoding="utf-8"))["quality_on_subset"]
    assert set(CANDIDATES) <= set(quality)
    assert quality["torch-fp32"]["top1_agree"] == 1.0


def test_a_bare_run_without_score_files_says_skipped(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["--out-dir", str(tmp_path)]) == 0
    assert "SKIPPED" in capsys.readouterr().out


def test_score_files_are_found_reference_first_and_not_without_it(tmp_path: Path) -> None:
    sub = tmp_path / "calls-sub-scores"
    sub.mkdir()
    (sub / "gguf-q8_0.json").write_text("{}")
    assert _found(tmp_path) == []
    (sub / "torch-fp32.json").write_text("{}")
    assert [f.stem for f in _found(tmp_path)] == ["torch-fp32", "gguf-q8_0"]


def test_spearman_reads_the_order_not_the_scale() -> None:
    assert _spearman([0.1, 0.5, 0.9], [0.0, 0.2, 0.3]) == 1.0
    assert _spearman([0.1, 0.5, 0.9], [0.9, 0.5, 0.1]) == -1.0
    assert _spearman([0.1, 0.9], [0.1, 0.9]) is None
