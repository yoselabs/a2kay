"""The research step of ``a2kay migrate`` (``a2kay_migrations/planning/research_projects.py``, ADR 0085, vault format 12).

A project's ``research`` list is copied onto each target research's ``projects`` (the dependent names what it serves) and
dropped from the project. An entry whose research does not exist is asked (ADR 0084), never skipped; a second run changes nothing.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from a2kay.app import init_vault
from a2kay_migrations.planning.research_projects import migrate_research_projects
from a2kay_migrations.questions import Inquiry

if TYPE_CHECKING:
    from collections.abc import Mapping
    from pathlib import Path

    from a2kay.core.vault.layout import VaultLayout

_HARBOR = "Projects/harbor/README.md"
_TIDES = "Researches/tides/README.md"
_SILT = "Researches/silt/README.md"


def _vault(tmp_path: Path) -> VaultLayout:
    return init_vault("kay-test", vault_root=tmp_path / "vault", config_root=tmp_path / "config")


def _put(layout: VaultLayout, rel: str, text: str) -> None:
    path = layout.vault_root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _read(layout: VaultLayout, rel: str) -> str:
    return (layout.vault_root / rel).read_text(encoding="utf-8")


def _run(layout: VaultLayout, answers: Mapping[str, object] | None = None) -> tuple[list[str], Inquiry]:
    said: list[str] = []
    inquiry = Inquiry(answers)
    migrate_research_projects(layout, said.append, inquiry)
    return said, inquiry


def _project(research: str = "research: ['[[research/tides|Tides]]', research/silt]\n") -> str:
    return f"---\ntype: project\ntitle: Harbor\n{research}---\nWhat.\n"


def _research(slug: str, extra: str = "") -> str:
    return f"---\ntype: research\ntitle: {slug.title()}\n{extra}---\nQuestion.\n"


def test_each_entry_lands_on_its_research_and_the_field_leaves_the_project(tmp_path: Path) -> None:
    layout = _vault(tmp_path)
    _put(layout, _HARBOR, _project())
    _put(layout, _TIDES, _research("tides"))
    _put(layout, _SILT, _research("silt"))
    said, inquiry = _run(layout)
    assert not inquiry.open
    assert _read(layout, _HARBOR) == _project(research="")
    assert "projects:\n  - '[[project/harbor|Harbor]]'\n" in _read(layout, _TIDES)
    assert "projects:\n  - '[[project/harbor|Harbor]]'\n" in _read(layout, _SILT)
    assert any("harbor" in s and "2" in s for s in said)


def test_an_existing_projects_list_gains_the_project_once(tmp_path: Path) -> None:
    layout = _vault(tmp_path)
    _put(layout, _HARBOR, _project("research: [research/tides]\n"))
    _put(layout, _TIDES, _research("tides", "projects:\n  - '[[project/quay|Quay]]'\n"))
    _run(layout)
    text = _read(layout, _TIDES)
    assert "[[project/quay|Quay]]" in text
    assert text.count("project/harbor") == 1


def test_a_research_already_naming_the_project_is_left_and_the_field_dropped(tmp_path: Path) -> None:
    layout = _vault(tmp_path)
    _put(layout, _HARBOR, _project("research: [research/tides]\n"))
    already = _research("tides", "projects: ['[[project/harbor|Harbor]]']\n")
    _put(layout, _TIDES, already)
    _run(layout)
    assert _read(layout, _TIDES) == already
    assert _read(layout, _HARBOR) == _project(research="")


def test_a_second_run_changes_nothing(tmp_path: Path) -> None:
    layout = _vault(tmp_path)
    _put(layout, _HARBOR, _project("research: [research/tides]\n"))
    _put(layout, _TIDES, _research("tides"))
    _run(layout)
    before = (_read(layout, _HARBOR), _read(layout, _TIDES))
    said, inquiry = _run(layout)
    assert (_read(layout, _HARBOR), _read(layout, _TIDES)) == before
    assert not said
    assert not inquiry.open


def test_a_missing_research_is_asked_and_the_project_keeps_its_entry(tmp_path: Path) -> None:
    layout = _vault(tmp_path)
    _put(layout, _HARBOR, _project())
    _put(layout, _TIDES, _research("tides"))
    _, inquiry = _run(layout)
    assert [q.id for q in inquiry.open] == ["research-missing:harbor:silt"]
    assert inquiry.open[0].options == ("drop", "create")
    assert "research: " in _read(layout, _HARBOR)
    assert "project/harbor" in _read(layout, _TIDES)


@pytest.mark.parametrize(("answer", "made"), [("create", True), ("drop", False)])
def test_the_answer_creates_the_research_or_drops_the_entry(tmp_path: Path, answer: str, made: bool) -> None:
    layout = _vault(tmp_path)
    _put(layout, _HARBOR, _project())
    _put(layout, _TIDES, _research("tides"))
    _, inquiry = _run(layout, {"research-missing:harbor:silt": answer})
    assert not inquiry.open
    assert _read(layout, _HARBOR) == _project(research="")
    assert (layout.vault_root / _SILT).exists() is made
    if made:
        assert "type: research" in _read(layout, _SILT)
        assert "[[project/harbor|Harbor]]" in _read(layout, _SILT)


def test_a_vault_past_format_12_is_never_asked(tmp_path: Path) -> None:
    layout = _vault(tmp_path)
    _put(layout, _HARBOR, _project())
    inquiry = Inquiry(active=False)
    migrate_research_projects(layout, lambda _s: None, inquiry)
    assert not inquiry.open
    assert _read(layout, _HARBOR) == _project()
