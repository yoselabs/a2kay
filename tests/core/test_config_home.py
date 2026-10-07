"""The config home resolves from a2kay's own variables and nothing else (layer-contract)."""

from __future__ import annotations

from typing import TYPE_CHECKING

from a2kay.core.layout import VaultLayout

if TYPE_CHECKING:
    from pathlib import Path

    import pytest


def test_a_former_config_tree_is_left_alone(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    former = tmp_path / "old" / "a2kay" / "default"
    former.mkdir(parents=True)
    (former / "audit.duckdb").write_text("history", encoding="utf-8")
    monkeypatch.setenv("A2KIT_CONFIG_HOME", str(tmp_path / "old"))
    monkeypatch.setenv("A2KAY_CONFIG_HOME", str(tmp_path / "new"))

    layout = VaultLayout.resolve("default", tmp_path / "vault")

    assert layout.config_root == tmp_path / "new"
    assert (former / "audit.duckdb").read_text(encoding="utf-8") == "history"
    assert not (tmp_path / "new" / "a2kay").exists()
