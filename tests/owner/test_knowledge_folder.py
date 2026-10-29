"""The knowledge folder's file rules that a scenario cannot reach cheaply: a clone, a broken `.mcp.json`, a CLAUDE.md the owner has."""

from __future__ import annotations

import json
import subprocess
from typing import TYPE_CHECKING

import pytest

from a2kay.owner.knowledge_folder import KnowledgeFolderError, set_up

if TYPE_CHECKING:
    from pathlib import Path


def _set_up(root: Path, *, clone: str | None = None, token: str | None = None) -> list[str]:
    return set_up(root, instance="default", url="http://127.0.0.1:8000/mcp/", token=token or "t0k", remote=False, clone=clone)


def _git(*args: str, cwd: Path) -> None:
    subprocess.run(["git", "-c", "user.name=T", "-c", "user.email=t@example.org", *args], cwd=cwd, check=True, capture_output=True)


def test_a_second_machine_clones_the_vault_into_vault_once(tmp_path: Path) -> None:
    source = tmp_path / "source"
    source.mkdir()
    _git("init", "-q", cwd=source)
    (source / "note.md").write_text("hello\n", encoding="utf-8")
    _git("add", ".", cwd=source)
    _git("commit", "-q", "-m", "first", cwd=source)

    root = tmp_path / "Knowledge"
    assert "Vault/: cloned" in _set_up(root, clone=str(source))
    assert (root / "Vault" / "note.md").read_text(encoding="utf-8") == "hello\n"
    assert "Vault/: kept" in _set_up(root, clone=str(source)), "a filled Vault/ is never cloned over"


def test_a_failed_clone_leaves_no_empty_vault_behind(tmp_path: Path) -> None:
    root = tmp_path / "Knowledge"
    with pytest.raises(KnowledgeFolderError, match="could not clone"):
        _set_up(root, clone=str(tmp_path / "no-such-repo"))
    assert not (root / "Vault").exists()


def test_a_broken_mcp_json_is_reported_and_nothing_is_written(tmp_path: Path) -> None:
    root = tmp_path / "Knowledge"
    root.mkdir()
    (root / ".mcp.json").write_text("{not json", encoding="utf-8")
    with pytest.raises(KnowledgeFolderError, match="not valid JSON"):
        _set_up(root)
    assert sorted(p.name for p in root.iterdir()) == [".mcp.json"]


def test_a_claude_md_the_owner_has_gets_the_region_and_stays_a_file(tmp_path: Path) -> None:
    root = tmp_path / "Knowledge"
    root.mkdir()
    (root / "CLAUDE.md").write_text("Mine.\n", encoding="utf-8")
    assert "CLAUDE.md: updated" in _set_up(root)
    text = (root / "CLAUDE.md").read_text(encoding="utf-8")
    assert text.startswith("Mine.") and "Vault/" in text
    assert not (root / "CLAUDE.md").is_symlink()


def test_an_existing_server_entry_is_not_rewritten(tmp_path: Path) -> None:
    root = tmp_path / "Knowledge"
    _set_up(root)
    assert ".mcp.json: kept" in _set_up(root, token="rotated")
    assert "rotated" not in (root / ".mcp.json").read_text(encoding="utf-8")
    assert (root / ".mcp.json").stat().st_mode & 0o777 == 0o600


def test_user_settings_need_a_vault_on_this_machine(tmp_path: Path) -> None:
    with pytest.raises(KnowledgeFolderError, match="remote"):
        set_up(
            tmp_path / "Knowledge",
            instance="default",
            url="https://kay.example.org/mcp/",
            token="t",
            remote=True,
            user_settings=tmp_path / "s.json",
        )
    assert not (tmp_path / "Knowledge").exists()


def test_a_settings_file_that_is_not_json_stops_the_setup_before_anything_is_written(tmp_path: Path) -> None:
    root = tmp_path / "Knowledge"
    (root / ".claude").mkdir(parents=True)
    (root / ".claude" / "settings.json").write_text("{nope", encoding="utf-8")
    with pytest.raises(KnowledgeFolderError, match="not valid JSON"):
        _set_up(root)
    assert sorted(p.name for p in root.iterdir()) == [".claude"]


def test_the_vault_guard_hook_is_added_once_beside_the_owners_hooks(tmp_path: Path) -> None:
    root = tmp_path / "Knowledge"
    (root / ".claude").mkdir(parents=True)
    own = {"matcher": "Bash", "hooks": [{"type": "command", "command": "echo mine"}]}
    (root / ".claude" / "settings.json").write_text(json.dumps({"hooks": {"PreToolUse": [own]}}), encoding="utf-8")

    for _ in range(2):
        set_up(root, instance="kay-demo", url="http://127.0.0.1:8000/mcp/", token="t", remote=False)

    entries = json.loads((root / ".claude" / "settings.json").read_text(encoding="utf-8"))["hooks"]["PreToolUse"]
    assert entries[0] == own
    assert len(entries) == 2
    assert "vault-guard" in entries[1]["hooks"][0]["command"]


def test_a_vault_that_lets_agents_read_files_gets_no_guard(tmp_path: Path) -> None:
    root = tmp_path / "Knowledge"
    (root / "Vault" / ".a2kay").mkdir(parents=True)
    (root / "Vault" / ".a2kay" / "config.yml").write_text("agent_access: files\n", encoding="utf-8")

    lines = _set_up(root)

    assert not (root / ".claude" / "settings.json").exists()
    assert any("not guarded" in line for line in lines)


def test_a_vault_that_says_mcp_only_is_guarded(tmp_path: Path) -> None:
    root = tmp_path / "Knowledge"
    (root / "Vault" / ".a2kay").mkdir(parents=True)
    (root / "Vault" / ".a2kay" / "config.yml").write_text("storage: repo\nagent_access: mcp\n", encoding="utf-8")

    _set_up(root)

    assert "Read(" in (root / ".claude" / "settings.json").read_text(encoding="utf-8")


def test_a_broken_vault_config_stops_the_setup(tmp_path: Path) -> None:
    root = tmp_path / "Knowledge"
    (root / "Vault" / ".a2kay").mkdir(parents=True)
    (root / "Vault" / ".a2kay" / "config.yml").write_text("agent_access: sometimes\n", encoding="utf-8")

    with pytest.raises(KnowledgeFolderError, match=r"config\.yml"):
        _set_up(root)
