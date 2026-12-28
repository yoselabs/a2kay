"""The assessment step of ``a2kay migrate`` (``a2kay_migrations/knowledge/assessments.py``, ADR 0081, vault format 10).

``assessment.confidence`` is removed: status and the strength of the evidence say how sure we are (ADR 0043). An
assessment that still holds the field would be refused on its next write, so the step drops that one line from the
front matter of each assessment and says how many it moved.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from a2kay.app import init_vault
from a2kay_migrations.knowledge.assessments import migrate_assessments

if TYPE_CHECKING:
    from pathlib import Path

    from a2kay.core.vault.layout import VaultLayout

_NOTE = "Assessments/31-tide-tables-are-wrong.md"


def _vault(tmp_path: Path) -> VaultLayout:
    return init_vault("kay-test", vault_root=tmp_path / "vault", config_root=tmp_path / "config")


def _put(layout: VaultLayout, rel: str, text: str) -> None:
    path = layout.vault_root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _read(layout: VaultLayout, rel: str) -> str:
    return (layout.vault_root / rel).read_text(encoding="utf-8")


def _run(layout: VaultLayout) -> list[str]:
    said: list[str] = []
    migrate_assessments(layout, said.append)
    return said


def _note(kind: str = "assessment", confidence: str | None = None) -> str:
    extra = f"confidence: {confidence}\n" if confidence is not None else ""
    return f"---\ntype: {kind}\nid: 31\nstatus: open\n{extra}---\nconfidence: stays in the body\n"


@pytest.mark.parametrize("quote", ["", '"', "'"])
def test_the_field_is_dropped_and_nothing_else_moves(tmp_path: Path, quote: str) -> None:
    layout = _vault(tmp_path)
    _put(layout, _NOTE, _note(confidence=f"{quote}medium{quote}"))
    said = _run(layout)
    assert _read(layout, _NOTE) == _note()
    assert said == [f"confidence was dropped from 1 assessment(s), status and the evidence say how sure we are: {_NOTE}"]


def test_another_kind_holding_the_word_and_an_assessment_without_it_are_left_alone(tmp_path: Path) -> None:
    layout = _vault(tmp_path)
    _put(layout, "Observations/2026/10/gauge.md", _note("observation", "high"))
    _put(layout, _NOTE, _note())
    assert _run(layout) == []
    assert _read(layout, "Observations/2026/10/gauge.md") == _note("observation", "high")
    assert _read(layout, _NOTE) == _note()


def test_a_second_run_changes_nothing_and_says_nothing(tmp_path: Path) -> None:
    layout = _vault(tmp_path)
    _put(layout, _NOTE, _note(confidence="low"))
    _run(layout)
    first = _read(layout, _NOTE)
    assert _run(layout) == []
    assert _read(layout, _NOTE) == first
