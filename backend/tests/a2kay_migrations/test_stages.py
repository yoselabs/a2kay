"""The stage step of ``a2kay migrate`` (``a2kay_migrations/planning/stages.py``, ADR 0083, vault format 11).

A project's ``stages`` list of names becomes stage entities under it, in the list's order; a note under the project (or
naming it in ``projects``) whose ``stage`` is one of those names links the stage entity; the list is dropped. A name that
matches nothing is reported and left; a second run finds nothing to do.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from a2kay.app import init_vault
from a2kay_migrations.planning.stages import migrate_stages
from a2kay_migrations.questions import Inquiry

if TYPE_CHECKING:
    from collections.abc import Mapping
    from pathlib import Path

    from a2kay.core.vault.layout import VaultLayout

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


def _ask(layout: VaultLayout, answers: Mapping[str, object] | None = None) -> tuple[list[str], Inquiry]:
    said: list[str] = []
    inquiry = Inquiry(answers)
    migrate_stages(layout, said.append, inquiry)
    return said, inquiry


def _run(layout: VaultLayout, answers: Mapping[str, object] | None = None) -> list[str]:
    return _ask(layout, answers)[0]


def _ids(inquiry: Inquiry) -> list[str]:
    return [q.id for q in inquiry.open]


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


_CHART = "Projects/harbor/docs/chart.md"
_NAME = "stage-name:harbor:Launch"


def test_a_name_no_stage_has_is_asked_about_and_the_page_left(tmp_path: Path) -> None:
    layout = _vault(tmp_path)
    _put(layout, _README, _project())
    _put(layout, _CHART, _page("Launch"))
    _, inquiry = _ask(layout)
    assert _read(layout, _CHART) == _page("Launch")
    question = next(q for q in inquiry.open if q.id == _NAME)
    assert question.ref == "project/harbor"
    assert question.options == ("create", "drop", "map:Survey", "map:Dredging")
    assert _CHART in question.ask


def test_create_makes_the_stage_and_links_the_page(tmp_path: Path) -> None:
    layout = _vault(tmp_path)
    _put(layout, _README, _project())
    _put(layout, _CHART, _page("Launch"))
    _ask(layout)
    _, inquiry = _ask(layout, {_NAME: "create"})
    assert _read(layout, _CHART) == _page("'[[stage/3|Launch]]'")
    assert "title: Launch" in _read(layout, "Projects/harbor/stages/0003-launch.md")
    assert "handle: 3" in _read(layout, "Projects/harbor/stages/0003-launch.md")
    assert _NAME not in _ids(inquiry)


def test_map_links_the_named_stage_and_drop_removes_the_line(tmp_path: Path) -> None:
    layout = _vault(tmp_path)
    _put(layout, _README, _project())
    _put(layout, _CHART, _page("Launch"))
    _put(layout, "Projects/harbor/docs/other.md", _page("Launch"))
    _ask(layout)
    _ask(layout, {_NAME: "map:Survey"})
    assert _read(layout, _CHART) == _page("'[[stage/1|Survey]]'")
    assert _read(layout, "Projects/harbor/docs/other.md") == _page("'[[stage/1|Survey]]'")
    _put(layout, _CHART, _page("Launch"))
    _ask(layout, {_NAME: "drop"})
    assert _read(layout, _CHART) == "---\ntype: doc\ntitle: Chart\n---\nBody mentions stage: Survey.\n"


def test_an_answer_that_is_not_allowed_reopens_the_question_and_leaves_the_page(tmp_path: Path) -> None:
    layout = _vault(tmp_path)
    _put(layout, _README, _project())
    _put(layout, _CHART, _page("Launch"))
    _, inquiry = _ask(layout, {_NAME: "map:Nowhere"})
    assert _read(layout, _CHART) == _page("Launch")
    assert "'map:Nowhere' is not allowed" in next(q.ask for q in inquiry.open if q.id == _NAME)


def test_an_alphabetical_list_asks_for_its_order_and_defers_the_project(tmp_path: Path) -> None:
    layout = _vault(tmp_path)
    _put(layout, _README, _project(stages="stages: [Dredging, Survey]\n"))
    _, inquiry = _ask(layout)
    assert "stage-order:harbor" in _ids(inquiry)
    assert "stages: [Dredging, Survey]" in _read(layout, _README)
    assert not (layout.vault_root / "Projects/harbor/stages").exists()
    _ask(layout, {"stage-order:harbor": ["Survey", "Dredging"]})
    assert "title: Survey" in _read(layout, _STAGE_1)
    assert "stages:" not in _read(layout, _README)


def test_keep_accepts_the_alphabetical_order(tmp_path: Path) -> None:
    layout = _vault(tmp_path)
    _put(layout, _README, _project(stages="stages: [Dredging, Survey]\n"))
    _ask(layout, {"stage-order:harbor": "keep"})
    assert "title: Dredging" in _read(layout, "Projects/harbor/stages/0001-dredging.md")


def test_an_order_that_is_not_the_same_names_is_refused(tmp_path: Path) -> None:
    layout = _vault(tmp_path)
    _put(layout, _README, _project(stages="stages: [Dredging, Survey]\n"))
    _, inquiry = _ask(layout, {"stage-order:harbor": ["Survey", "Launch"]})
    assert "stage-order:harbor" in _ids(inquiry)
    assert "stages: [Dredging, Survey]" in _read(layout, _README)


def test_an_undated_stage_asks_for_dates_and_an_answer_writes_them(tmp_path: Path) -> None:
    layout = _vault(tmp_path)
    _put(layout, _README, _project())
    _, inquiry = _ask(layout)
    assert _ids(inquiry) == ["stage-dates:stage/1", "stage-dates:stage/2"]
    _, inquiry = _ask(layout, {"stage-dates:stage/1": "2026-01-05..2026-02-01", "stage-dates:stage/2": "unknown"})
    assert "starts_on: 2026-01-05\nends_on: 2026-02-01\n---" in _read(layout, _STAGE_1)
    assert inquiry.open == []


def test_a_half_open_range_and_a_backwards_one(tmp_path: Path) -> None:
    layout = _vault(tmp_path)
    _put(layout, _README, _project())
    _, inquiry = _ask(layout, {"stage-dates:stage/1": "..2026-02-01", "stage-dates:stage/2": "2026-03-01..2026-02-01"})
    assert "ends_on: 2026-02-01" in _read(layout, _STAGE_1)
    assert "starts_on" not in _read(layout, _STAGE_1)
    assert _ids(inquiry) == ["stage-dates:stage/2"]


def test_the_answered_migration_is_idempotent_and_asks_nothing_once_the_vault_is_past_the_format(tmp_path: Path) -> None:
    layout = _vault(tmp_path)
    _put(layout, _README, _project())
    _put(layout, _CHART, _page("Launch"))
    answers = {_NAME: "create", "stage-dates:stage/1": "unknown", "stage-dates:stage/2": "unknown", "stage-dates:stage/3": "unknown"}
    _ask(layout)
    _ask(layout, answers)
    before = {p: p.read_text(encoding="utf-8") for p in layout.vault_root.rglob("*.md")}
    said, inquiry = _ask(layout, answers)
    assert said == []
    assert inquiry.open == []
    assert before == {p: p.read_text(encoding="utf-8") for p in layout.vault_root.rglob("*.md")}
    done = Inquiry(active=False)
    migrate_stages(layout, lambda _s: None, done)
    assert done.open == []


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
