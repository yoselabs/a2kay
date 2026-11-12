"""The stage step of ``a2kay migrate`` (``a2kay_migrations/stages.py``, ADR 0083, vault format 11).

A project's ``stages`` list of names becomes stage entities under it, in the list's order; a note under the project (or
naming it in ``projects``) whose ``stage`` is one of those names links the stage entity; the list is dropped. A name that
matches nothing is reported and left; a second run finds nothing to do.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from a2kay.app import init_vault
from a2kay_migrations.stages import migrate_stages

if TYPE_CHECKING:
    from pathlib import Path

    from a2kay.core.layout import VaultLayout

_README = "Projects/harbor/README.md"
_STAGE_1 = "Projects/harbor/stages/0001-survey.md"
_MADE = "harbor: 2 stage(s) made from its stages list, in the list's order (check it: a list kept alphabetically lost its order)"
_STAGE_2 = "Projects/harbor/stages/0002-dredging.md"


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
    migrate_stages(layout, said.append)
    return said


def _project(stages: str = "stages: [Survey, Dredging]\n") -> str:
    return f"---\ntype: project\ntitle: Harbor\n{stages}---\nWhat.\n"


def _page(stage: str, projects: str = "") -> str:
    return f"---\ntype: doc\ntitle: Chart\nstage: {stage}\n{projects}---\nBody mentions stage: Survey.\n"


def test_each_name_becomes_a_stage_in_list_order_and_the_list_is_dropped(tmp_path: Path) -> None:
    layout = _vault(tmp_path)
    _put(layout, _README, _project())
    said = _run(layout)
    assert _read(layout, _README) == _project(stages="")
    assert "type: stage" in _read(layout, _STAGE_1)
    assert "title: Survey" in _read(layout, _STAGE_1)
    assert "handle: 1" in _read(layout, _STAGE_1)
    assert "handle: 2" in _read(layout, _STAGE_2)
    assert said == [
        "harbor: 2 stage(s) made from its stages list, in the list's order (check it: a list kept alphabetically lost its order)"
    ]


def test_a_block_list_is_read_and_dropped_too(tmp_path: Path) -> None:
    layout = _vault(tmp_path)
    _put(layout, _README, _project(stages="stages:\n  - Survey\n  - Dredging\n"))
    _run(layout)
    assert _read(layout, _README) == _project(stages="")
    assert "title: Dredging" in _read(layout, _STAGE_2)


def test_a_page_under_the_project_and_a_conversation_naming_it_get_the_link(tmp_path: Path) -> None:
    layout = _vault(tmp_path)
    _put(layout, _README, _project())
    _put(layout, "Projects/harbor/docs/chart.md", _page("Dredging"))
    _put(layout, "Conversations/2026/10/2026-10-02_09-00-00Z.md", _page("Survey", "projects: ['[[project/harbor|Harbor]]']\n"))
    _run(layout)
    assert _read(layout, "Projects/harbor/docs/chart.md") == _page("'[[stage/2|Dredging]]'")
    assert "stage: '[[stage/1|Survey]]'" in _read(layout, "Conversations/2026/10/2026-10-02_09-00-00Z.md")


def test_a_name_no_stage_has_is_reported_and_left(tmp_path: Path) -> None:
    layout = _vault(tmp_path)
    _put(layout, _README, _project())
    _put(layout, "Projects/harbor/docs/chart.md", _page("Launch"))
    said = _run(layout)
    assert _read(layout, "Projects/harbor/docs/chart.md") == _page("Launch")
    assert any("Projects/harbor/docs/chart.md" in line and "Launch" in line for line in said)


def test_a_second_run_changes_nothing(tmp_path: Path) -> None:
    layout = _vault(tmp_path)
    _put(layout, _README, _project())
    _put(layout, "Projects/harbor/docs/chart.md", _page("Survey"))
    _run(layout)
    before = {p: p.read_text(encoding="utf-8") for p in layout.vault_root.rglob("*.md")}
    assert _run(layout) == []
    assert before == {p: p.read_text(encoding="utf-8") for p in layout.vault_root.rglob("*.md")}


def test_ids_run_on_across_projects_and_continue_from_the_highest_stage_in_the_vault(tmp_path: Path) -> None:
    layout = _vault(tmp_path)
    _put(layout, "Projects/quay/README.md", _project(stages="stages: [Build]\n"))
    _put(layout, _README, _project(stages="stages: [Survey]\n"))
    _put(layout, "Projects/quay/stages/0007-old.md", "---\ntype: stage\ntitle: Old\nhandle: 1\n---\n")
    _run(layout)
    assert "title: Survey" in _read(layout, "Projects/harbor/stages/0008-survey.md")
    assert "title: Build" in _read(layout, "Projects/quay/stages/0009-build.md")
    assert "handle: 2" in _read(layout, "Projects/quay/stages/0009-build.md")
