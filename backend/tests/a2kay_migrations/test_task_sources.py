"""The task-sources step of ``a2kay migrate`` (``a2kay_migrations/planning/task_sources.py``, ADR 0075 amendment, vault format 14).

``task.sources`` is retired for ``derived_from`` (ADR 0075): each task's ``sources`` links move into ``derived_from``
(once each, after the links it already names) and ``sources`` is emptied. Nothing else in a file moves, no task is
created or deleted, and a second run finds nothing to do.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from a2kay.app import init_vault
from a2kay.core.vault.vault_format import VAULT_FORMAT, read_format, write_format
from a2kay_migrations.migrate import migrate_vault
from a2kay_migrations.planning.task_sources import migrate_task_sources

if TYPE_CHECKING:
    from pathlib import Path

    from a2kay.core.vault.layout import VaultLayout

_CALL = "Conversations/2026/10/2026-10-13_17-31-22Z.md"
_TASK = "Tasks/1-send-the-gauge-report.md"
_LINK = "'[[conversation/2026-10-13_17-31-22Z]]'"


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
    migrate_task_sources(layout, said.append)
    return said


def _task(held: str, kind: str = "task") -> str:
    return f"---\ntype: {kind}\nhandle: 1\ntitle: Send the gauge report\n{held}status: open\n---\nsources: stays in the body\n"


def test_sources_move_into_derived_from_and_nothing_else_moves(tmp_path: Path) -> None:
    layout = _vault(tmp_path)
    _put(layout, _TASK, _task(f"sources: [{_LINK}]\n"))
    said = _run(layout)
    assert _read(layout, _TASK) == _task(f"derived_from:\n  - {_LINK}\n")
    assert said == [f"task.sources moved into derived_from on 1 task(s), sources is retired: {_TASK}"]


def test_a_block_list_joins_the_derived_from_it_has_without_a_duplicate(tmp_path: Path) -> None:
    layout = _vault(tmp_path)
    other = "'[[conversation/2026-10-14_09-00-00Z]]'"
    held = f"derived_from: [{other}]\nsources:\n  - {_LINK}\n  - {other}\n"
    _put(layout, _TASK, _task(held))
    _run(layout)
    assert _read(layout, _TASK) == _task(f"derived_from:\n  - {other}\n  - {_LINK}\n")


def test_a_task_without_sources_and_another_kind_holding_them_are_left_alone(tmp_path: Path) -> None:
    layout = _vault(tmp_path)
    plain = _task(f"derived_from: [{_LINK}]\n")
    _put(layout, _TASK, plain)
    _put(layout, "Docs/2-note.md", _task(f"sources: [{_LINK}]\n", kind="doc"))
    assert _run(layout) == []
    assert _read(layout, _TASK) == plain
    assert _read(layout, "Docs/2-note.md") == _task(f"sources: [{_LINK}]\n", kind="doc")


def test_an_empty_sources_is_dropped_and_a_second_run_changes_nothing(tmp_path: Path) -> None:
    layout = _vault(tmp_path)
    _put(layout, _TASK, _task("sources: []\n"))
    _run(layout)
    assert _read(layout, _TASK) == _task("")
    _put(layout, "Tasks/3-other.md", _task(f"sources: [{_LINK}]\n"))
    _run(layout)
    before = _read(layout, "Tasks/3-other.md")
    assert _run(layout) == []
    assert _read(layout, "Tasks/3-other.md") == before


@pytest.mark.parametrize("recorded", [13])
def test_migrate_takes_a_format_13_vault_to_the_current_one_and_is_idempotent(tmp_path: Path, recorded: int) -> None:
    layout = _vault(tmp_path)
    _put(layout, _CALL, "---\ntype: conversation\nstarted_at: 2026-10-13T17:31:22Z\n---\nMinutes.\n")
    _put(layout, _TASK, _task(f"sources: [{_LINK}]\n"))
    write_format(layout.vault_root, recorded)
    said: list[str] = []
    assert migrate_vault(layout, said.append) == []
    assert read_format(layout.vault_root) == VAULT_FORMAT
    assert recorded < VAULT_FORMAT
    assert f"derived_from:\n  - {_LINK}\n" in _read(layout, _TASK)
    assert "sources" not in _read(layout, _TASK).split("---")[1]
    assert (layout.vault_root / _CALL).is_file()
    assert any(f"vault format {recorded} -> {VAULT_FORMAT}" in s for s in said)
    again: list[str] = []
    migrate_vault(layout, again.append)
    assert again == []
