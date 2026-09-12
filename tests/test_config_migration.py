"""One-time relocation of a2kay's derived tree off the old a2kit-named config home.

Post-eviction, `default_config_root()` resolves `$A2KAY_CONFIG_HOME`/XDG (no a2kit).
On first boot against the default home, `VaultLayout.resolve` migrates any derived
tree the pre-eviction build left under the a2kit-named root — audit history is not
regenerable, so it must move, not rebuild. These pin that move (and its guards).
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from a2kay.core.layout import VaultLayout
from a2kay.services.ontology_store import migrate_legacy_config

if TYPE_CHECKING:
    from pathlib import Path

    import pytest


def test_migrates_the_legacy_a2kay_tree(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    legacy_home = tmp_path / "old"
    new_home = tmp_path / "new"
    monkeypatch.setenv("A2KIT_CONFIG_HOME", str(legacy_home))  # old resolver reads this
    monkeypatch.setenv("A2KAY_CONFIG_HOME", str(new_home))  # new resolver reads this

    # A pre-eviction derived tree: <legacy>/a2kay/<instance>/audit.duckdb.
    legacy_tree = legacy_home / "a2kay"
    (legacy_tree / "default").mkdir(parents=True)
    (legacy_tree / "default" / "audit.duckdb").write_text("history")

    moved = migrate_legacy_config(new_home)

    assert moved == new_home / "a2kay"
    assert (new_home / "a2kay" / "default" / "audit.duckdb").read_text() == "history"
    assert not legacy_tree.exists()  # moved, not copied


def test_does_not_clobber_an_existing_new_tree(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    legacy_home = tmp_path / "old"
    new_home = tmp_path / "new"
    monkeypatch.setenv("A2KIT_CONFIG_HOME", str(legacy_home))
    (legacy_home / "a2kay" / "default").mkdir(parents=True)
    (legacy_home / "a2kay" / "default" / "audit.duckdb").write_text("old")
    (new_home / "a2kay" / "default").mkdir(parents=True)
    (new_home / "a2kay" / "default" / "audit.duckdb").write_text("current")

    assert migrate_legacy_config(new_home) is None  # destination exists → no-op
    assert (new_home / "a2kay" / "default" / "audit.duckdb").read_text() == "current"
    assert (legacy_home / "a2kay" / "default" / "audit.duckdb").exists()  # legacy untouched


def test_noop_when_no_legacy_tree(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("A2KIT_CONFIG_HOME", str(tmp_path / "old"))  # nothing there
    assert migrate_legacy_config(tmp_path / "new") is None


def test_resolve_with_explicit_config_root_never_migrates(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # An explicit config_root (tests, alt instances) bypasses the default-home migration.
    legacy_home = tmp_path / "old"
    monkeypatch.setenv("A2KIT_CONFIG_HOME", str(legacy_home))
    (legacy_home / "a2kay" / "default").mkdir(parents=True)
    (legacy_home / "a2kay" / "default" / "audit.duckdb").write_text("history")

    layout = VaultLayout.resolve("default", tmp_path / "vault", tmp_path / "explicit")
    assert layout.config_root == tmp_path / "explicit"
    assert (legacy_home / "a2kay" / "default" / "audit.duckdb").exists()  # untouched
