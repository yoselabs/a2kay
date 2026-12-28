"""Classifying a migration plan lossless or lossy (``a2kay_migrations/lossiness.py``, epic a2kay-0fw0 design 2).

``plan_migration`` runs every step on a copy; comparing the copy with the original says whether a run only adds, moves or
reshapes data (lossless) or destroys some: a file deleted without a copy elsewhere, a front-matter key removed whose leaf
values the new file does not hold, or a note body changed. A step may declare its class; a declared lossless that the
comparison contradicts is an error, so the declaration is checked, not trusted.
"""

from __future__ import annotations

import ast
import inspect
from typing import TYPE_CHECKING

import pytest

from a2kay.app import init_vault
from a2kay_migrations import migrate as migrate_module
from a2kay_migrations.lossiness import STEP_CLASSES, ClassContradiction, check_declared, lossy_signals
from a2kay_migrations.migrate import _snapshot, classify_migration, plan_migration
from a2kay_migrations.planning.retired_commitments import migrate_retired_commitments
from a2kay_migrations.planning.task_sources import migrate_task_sources

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

    from a2kay.core.vault.layout import VaultLayout

_LINK = "'[[conversation/2026-10-13_17-31-22Z]]'"
_TASK = "Tasks/1-send-the-gauge-report.md"


def _note(front: str, body: str = "Body.\n") -> bytes:
    return f"---\n{front}---\n{body}".encode()


def _vault(tmp_path: Path) -> VaultLayout:
    return init_vault("kay-test", vault_root=tmp_path / "vault", config_root=tmp_path / "config")


def _put(layout: VaultLayout, rel: str, text: str) -> None:
    path = layout.vault_root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


# --- each lossy signal -------------------------------------------------------------------------------------------------


def test_a_deleted_file_is_lossy() -> None:
    before = {"Notes/a.md": _note("type: doc\n")}
    assert lossy_signals(before, {}) == ["Notes/a.md: deleted"]


def test_a_removed_key_whose_value_is_gone_is_lossy() -> None:
    before = {"Notes/a.md": _note("type: doc\nconfidence: high\n")}
    after = {"Notes/a.md": _note("type: doc\n")}
    assert lossy_signals(before, after) == ["Notes/a.md: dropped confidence"]


def test_a_changed_note_body_is_lossy() -> None:
    before = {"Notes/a.md": _note("type: doc\n", "Old minutes.\n")}
    after = {"Notes/a.md": _note("type: doc\n", "New minutes.\n")}
    assert lossy_signals(before, after) == ["Notes/a.md: body changed"]


# --- what is not lossy -------------------------------------------------------------------------------------------------


def test_a_value_moved_to_another_key_is_lossless() -> None:
    before = {"Tasks/1.md": _note(f"type: task\nsources: [{_LINK}]\n")}
    after = {"Tasks/1.md": _note(f"type: task\nderived_from:\n  - {_LINK}\n")}
    assert lossy_signals(before, after) == []


def test_a_renamed_key_and_an_added_key_are_lossless() -> None:
    before = {"Notes/a.md": _note("type: conversation\nrecorded_at: '2026-10-13'\n")}
    after = {"Notes/a.md": _note("type: conversation\nstarted_at: '2026-10-13'\nhandle: 1\n")}
    assert lossy_signals(before, after) == []


def test_a_moved_file_with_its_content_is_lossless() -> None:
    before = {"Calls/a.md": _note("type: call\ntitle: A\n")}
    after = {"Conversations/a.md": _note("type: conversation\ntitle: A\n")}
    assert lossy_signals(before, after) == []


def test_a_moved_file_whose_body_changed_is_lossy() -> None:
    before = {"Calls/a.md": _note("type: call\n", "Old.\n")}
    after = {"Conversations/a.md": _note("type: conversation\n", "New.\n")}
    assert lossy_signals(before, after) == ["Calls/a.md: deleted"]


def test_a_new_file_and_an_unchanged_vault_are_lossless() -> None:
    before = {"Notes/a.md": _note("type: doc\n")}
    assert lossy_signals(before, {**before, "Notes/b.md": _note("type: doc\n")}) == []
    assert lossy_signals(before, dict(before)) == []


def test_a_moved_non_note_file_is_lossless_only_when_its_bytes_are_kept() -> None:
    before = {".a2kay/ontology/old.yml": b"kind: old\n"}
    assert lossy_signals(before, {".a2kay/ontology/new.yml": b"kind: old\n"}) == []
    assert lossy_signals(before, {".a2kay/ontology/new.yml": b"kind: new\n"}) == [".a2kay/ontology/old.yml: deleted"]


# --- the plan carries the class ----------------------------------------------------------------------------------------


def test_a_plan_that_deletes_an_action_item_is_lossy(tmp_path: Path) -> None:
    layout = _vault(tmp_path)
    _put(layout, "Notes/item.md", "---\ntype: action_item\ntext: Send it\nstatus: open\n---\n")
    plan = classify_migration(layout, lambda _s: None)
    assert not plan.lossless
    assert "Notes/item.md: deleted" in plan.lossy


def test_a_plan_that_only_moves_a_value_is_lossless(tmp_path: Path) -> None:
    layout = _vault(tmp_path)
    _put(layout, _TASK, f"---\ntype: task\nhandle: 1\ntitle: Send the gauge report\nsources: [{_LINK}]\nstatus: open\n---\nBody.\n")
    plan = classify_migration(layout, lambda _s: None)
    assert plan.lossless
    assert plan.lossy == ()


def test_plan_migration_still_returns_the_questions_and_writes_nothing(tmp_path: Path) -> None:
    layout = _vault(tmp_path)
    _put(layout, "Notes/item.md", "---\ntype: action_item\ntext: Send it\nstatus: open\n---\n")
    assert plan_migration(layout, lambda _s: None) == []
    assert (layout.vault_root / "Notes/item.md").is_file()


# --- a declared class is checked ---------------------------------------------------------------------------------------


def test_a_step_declared_lossless_whose_copy_shows_a_deleted_file_fails() -> None:
    before = {"Notes/a.md": _note("type: doc\n")}
    with pytest.raises(ClassContradiction, match=r"deleted_a_file.*Notes/a\.md: deleted"):
        check_declared("deleted_a_file", "lossless", before, {})


def test_a_step_declared_lossy_may_change_nothing_or_destroy_data() -> None:
    before = {"Notes/a.md": _note("type: doc\n")}
    check_declared("quiet", "lossy", before, dict(before))
    check_declared("destroys", "lossy", before, {})


def _observed(layout: VaultLayout, step: Callable[..., None]) -> tuple[dict[str, bytes], dict[str, bytes]]:
    before = _snapshot(layout.vault_root)
    step(layout, lambda _s: None)
    return before, _snapshot(layout.vault_root)


def test_task_sources_is_declared_lossless_and_the_copy_agrees(tmp_path: Path) -> None:
    layout = _vault(tmp_path)
    _put(layout, _TASK, f"---\ntype: task\nhandle: 1\ntitle: Send the gauge report\nsources: [{_LINK}]\nstatus: open\n---\nBody.\n")
    before, after = _observed(layout, migrate_task_sources)
    assert before != after
    assert STEP_CLASSES["migrate_task_sources"] == "lossless"
    check_declared("migrate_task_sources", STEP_CLASSES["migrate_task_sources"], before, after)


def test_retired_commitments_is_declared_lossy_and_the_copy_agrees(tmp_path: Path) -> None:
    layout = _vault(tmp_path)
    _put(layout, "Notes/item.md", "---\ntype: action_item\ntext: Send it\nstatus: open\n---\n")
    _put(
        layout,
        "Conversations/2026/10/c.md",
        "---\ntype: conversation\nstarted_at: '2026-10-13'\nactions_reviewed:\n  abc: confirmed\n---\nM.\n",
    )
    before, after = _observed(layout, migrate_retired_commitments)
    assert STEP_CLASSES["migrate_retired_commitments"] == "lossy"
    assert lossy_signals(before, after) == ["Conversations/2026/10/c.md: dropped actions_reviewed.abc", "Notes/item.md: deleted"]


# --- every step has a class --------------------------------------------------------------------------------------------


def _steps_run_by_migrate_vault() -> set[str]:
    """The functions ``migrate_vault`` calls with the layout as first argument: each is a step."""
    tree = ast.parse(inspect.getsource(migrate_module.migrate_vault))
    found: set[str] = set()
    for call in (n for n in ast.walk(tree) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.args):
        first = call.args[0]
        if (isinstance(first, ast.Name) and first.id == "layout") or ast.unparse(first) == "layout.vault_root":
            found.add(call.func.id)  # pyrefly: ignore[missing-attribute]
    return found - {"read_format", "_entity_files", "_active_field_renames"}


def test_every_step_migrate_vault_runs_has_a_class_and_none_is_stale() -> None:
    steps = _steps_run_by_migrate_vault()
    assert "migrate_retired_commitments" in steps
    assert steps == set(STEP_CLASSES)
    assert set(STEP_CLASSES.values()) <= {"lossless", "lossy"}
