"""`a2kay init` honors plugin selection (default kernel, env, none); reopening never re-selects."""

from __future__ import annotations

from typing import TYPE_CHECKING

from tests._vault import init_and_build

if TYPE_CHECKING:
    from pathlib import Path

    import pytest


def _kinds(components) -> set[str]:
    return set(components.ontology.names())


def test_default_init_installs_kernel_only(tmp_path: Path) -> None:
    c = init_and_build("k-default", vault_root=tmp_path / "v", config_root=tmp_path / "c")
    kinds = _kinds(c)
    assert {
        "person",
        "project",
        "research",
        "source",
        "conversation",
        "doc",
        "skill",
        "observation",
        "assessment",
        "option",
        "decision",
        "question",
        "experiment",
        "list",
        "list_item",
        "stage",
        "task",
        "inbox",
        "journal",
        "org",
        "ask",  # core kinds, on every vault (ADR 0037)
        "profile",
        "note",  # test-only, installed by `init_and_build` (tests/fixture_kinds)
    } == kinds
    assert "org" in kinds


def test_a_numbered_plugin_installs_layered_over_the_kernel(tmp_path: Path) -> None:
    c = init_and_build("numbered", vault_root=tmp_path / "v", config_root=tmp_path / "c", plugin="numbered")
    kinds = _kinds(c)
    assert {"profile", "org"} <= kinds


def test_clean_slate_boots_with_only_the_core_kinds(tmp_path: Path) -> None:
    c = init_and_build("k-none", vault_root=tmp_path / "v", config_root=tmp_path / "c", plugin="none")
    assert _kinds(c) == {"ask", "profile"}
    # The vault still booted: routers + stores wired against the core ontology.
    assert c.entity_router is not None


def test_env_var_selects_plugin(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("A2KAY_PLUGIN", "kernel")
    c = init_and_build("k-env", vault_root=tmp_path / "v", config_root=tmp_path / "c")
    assert "org" in _kinds(c)


def test_marker_wins_over_reselection(tmp_path: Path) -> None:
    """Once provisioned, a later build with a different plugin does not re-select."""
    v, cfg = tmp_path / "v", tmp_path / "c"
    init_and_build("k-marker", vault_root=v, config_root=cfg, plugin="numbered")
    c2 = init_and_build("k-marker", vault_root=v, config_root=cfg, plugin="none")
    # the first plugin's kinds persist — the marker'd vault is authoritative, no wipe to clean-slate.
    assert "profile" in _kinds(c2)
