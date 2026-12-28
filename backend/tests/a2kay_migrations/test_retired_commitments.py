"""The retired-commitments step of ``a2kay migrate``
(``a2kay_migrations/planning/retired_commitments.py``, ADR 0075 amendment, vault format 15).

``action_item``, ``conversation.actions_reviewed`` and ``task.source_action`` are retired (ADR 0075 amendment, L6): an
``action_item`` file is deleted with the vault's copy of its kind file, a conversation loses ``actions_reviewed``, and a
task's ``source_action`` moves into ``derived_from`` and one excerpt. A legacy line is not converted into a task, nothing
else in a file moves, and a second run finds nothing to do.
"""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from a2kay.app import init_vault
from a2kay.core.vault.vault_format import VAULT_FORMAT, read_format, write_format
from a2kay_migrations.migrate import migrate_vault
from a2kay_migrations.planning.retired_commitments import migrate_retired_commitments

if TYPE_CHECKING:
    from a2kay.core.vault.layout import VaultLayout

_FIXTURES = Path(__file__).resolve().parents[1] / "usecases" / "fixtures" / "kinds_at_format_14"
_CALL = "Conversations/2026/10/2026-10-13_17-31-22Z.md"
_TASK = "Tasks/1-send-the-gauge-report.md"
_ITEM = "Notes/2026-10-13-send-the-gauge-report.md"
_LINK = "'[[conversation/2026-10-13_17-31-22Z]]'"
_QUOTE = "I will send the gauge report by Friday"
_SOURCE = f"source_action:\n  conversation: {_LINK}\n  line_key: 4c6ba9044bef\n  quote: {_QUOTE}\n"
_REVIEWED = "actions_reviewed:\n  4c6ba9044bef: confirmed\n  9d1c2a7b3e50: dismissed\n"
_EXCERPT = f"excerpts:\n  - record: {_LINK}\n    quote: '{_QUOTE}'\n"


def _vault(tmp_path: Path) -> VaultLayout:
    return init_vault("kay-test", vault_root=tmp_path / "vault", config_root=tmp_path / "config")


def _put(layout: VaultLayout, rel: str, text: str) -> None:
    path = layout.vault_root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _read(layout: VaultLayout, rel: str) -> str:
    return (layout.vault_root / rel).read_text(encoding="utf-8")


def _call(held: str = "") -> str:
    front = f"type: conversation\nstarted_at: 2026-10-13T17:31:22Z\n{held}medium: call"
    return f"---\n{front}\n---\nMinutes.\nactions_reviewed: stays in the body\n"


def _task(held: str, kind: str = "task") -> str:
    return f"---\ntype: {kind}\nhandle: 1\ntitle: Send the gauge report\n{held}status: open\n---\nsource_action: stays in the body\n"


def _item() -> str:
    return (
        f"---\ntype: action_item\ntext: Send the gauge report\nstatus: open\nowed_by: me\nline_key: 4c6ba9044bef\n"
        f"conversation: {_LINK}\n---\n"
    )


def _run(layout: VaultLayout) -> list[str]:
    said: list[str] = []
    migrate_retired_commitments(layout, said.append)
    return said


def test_an_action_item_file_is_deleted_and_no_task_is_made_from_it(tmp_path: Path) -> None:
    layout = _vault(tmp_path)
    _put(layout, _ITEM, _item())
    _put(layout, "Notes/3-other.md", _task("", kind="doc"))
    said = _run(layout)
    assert not (layout.vault_root / _ITEM).exists()
    assert (layout.vault_root / "Notes/3-other.md").is_file()
    assert not any("type: task" in p.read_text(encoding="utf-8") for p in layout.vault_root.rglob("*.md"))
    assert said == [f"1 action_item file(s) deleted, the legacy lines are not converted into tasks: {_ITEM}"]


def test_actions_reviewed_is_dropped_from_a_conversation_and_nothing_else_moves(tmp_path: Path) -> None:
    layout = _vault(tmp_path)
    _put(layout, _CALL, _call(_REVIEWED))
    said = _run(layout)
    assert _read(layout, _CALL) == _call()
    assert said == [f"conversation.actions_reviewed dropped on 1 conversation(s): {_CALL}"]


def test_source_action_moves_into_derived_from_and_one_excerpt(tmp_path: Path) -> None:
    layout = _vault(tmp_path)
    _put(layout, _TASK, _task(_SOURCE))
    said = _run(layout)
    assert _read(layout, _TASK) == _task(f"derived_from:\n  - {_LINK}\n{_EXCERPT}")
    assert said == [f"task.source_action moved into derived_from and an excerpt on 1 task(s): {_TASK}"]


def test_a_task_that_already_names_the_call_and_the_quote_gains_no_duplicate(tmp_path: Path) -> None:
    layout = _vault(tmp_path)
    held = f"derived_from:\n  - {_LINK}\n{_EXCERPT}"
    _put(layout, _TASK, _task(_SOURCE + held))
    _run(layout)
    assert _read(layout, _TASK) == _task(held)


def test_the_excerpts_a_task_has_are_kept_and_the_new_one_follows(tmp_path: Path) -> None:
    layout = _vault(tmp_path)
    other = "'[[conversation/2026-10-14_09-00-00Z]]'"
    held = f"derived_from:\n  - {other}\nexcerpts:\n  - record: {other}\n    quote: 'Again on Monday'\n"
    _put(layout, _TASK, _task(_SOURCE + held))
    _run(layout)
    assert _read(layout, _TASK) == _task(
        f"derived_from:\n  - {other}\n  - {_LINK}\n"
        f"excerpts:\n  - record: {other}\n    quote: 'Again on Monday'\n  - record: {_LINK}\n    quote: '{_QUOTE}'\n"
    )


def test_another_kind_holding_the_fields_and_a_clean_vault_are_left_alone(tmp_path: Path) -> None:
    layout = _vault(tmp_path)
    _put(layout, "Docs/2-note.md", _task(_SOURCE, kind="doc"))
    _put(layout, "Docs/4-note.md", _call(_REVIEWED).replace("conversation", "doc"))
    before = (_read(layout, "Docs/2-note.md"), _read(layout, "Docs/4-note.md"))
    assert _run(layout) == []
    assert (_read(layout, "Docs/2-note.md"), _read(layout, "Docs/4-note.md")) == before


def test_the_vault_copy_of_the_kind_file_goes_when_it_is_a_shipped_version_and_stays_when_edited(tmp_path: Path) -> None:
    layout = _vault(tmp_path)
    copy = layout.ontology_dir / "action_item.yml"
    copy.write_text((_FIXTURES / "action_item.yml").read_text(encoding="utf-8"), encoding="utf-8")
    assert _run(layout) == ["ontology/action_item.yml deleted: the kind is retired"]
    assert not copy.exists()
    copy.write_text((_FIXTURES / "action_item.yml").read_text(encoding="utf-8") + "  # mine\nextra: 1\n", encoding="utf-8")
    said = _run(layout)
    assert copy.is_file()
    assert said and said[0].startswith("kept ontology/action_item.yml")


def test_migrate_takes_a_format_14_vault_to_the_current_one_and_is_idempotent(tmp_path: Path) -> None:
    layout = _vault(tmp_path)
    (layout.ontology_dir / "action_item.yml").write_text((_FIXTURES / "action_item.yml").read_text(encoding="utf-8"), encoding="utf-8")
    _put(layout, _CALL, _call(_REVIEWED))
    _put(layout, _TASK, _task(_SOURCE))
    _put(layout, _ITEM, _item())
    write_format(layout.vault_root, 14)
    said: list[str] = []
    assert migrate_vault(layout, said.append) == []
    assert read_format(layout.vault_root) == VAULT_FORMAT == 15
    assert not (layout.vault_root / _ITEM).exists()
    assert not (layout.ontology_dir / "action_item.yml").exists()
    assert "actions_reviewed" not in _read(layout, _CALL).split("---")[1]
    assert "source_action" not in _read(layout, _TASK).split("---")[1]
    assert f"derived_from:\n  - {_LINK}\n" in _read(layout, _TASK)
    assert any("vault format 14 -> 15" in s for s in said)
    again: list[str] = []
    migrate_vault(layout, again.append)
    assert again == []
