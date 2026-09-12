"""discovery.sync_section + intro/health sync surfacing (a2kay-sync)."""

from __future__ import annotations

import asyncio
import subprocess
from typing import TYPE_CHECKING

import pytest

from a2kay.bootstrap.install import install_bootstrap
from a2kay.core.layout import VaultLayout
from a2kay.core.write_guard import WriteGuard
from a2kay.routers.meta import MetaRouter
from a2kay.services import discovery
from a2kay.services.graph_store import GraphStore
from a2kay.services.ontology_store import OntologyStore

if TYPE_CHECKING:
    from pathlib import Path

pytestmark = pytest.mark.git


def _git(cwd: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(cwd), *args], check=True, capture_output=True, text=True).stdout


def _layout(tmp_path: Path) -> tuple[VaultLayout, OntologyStore, GraphStore]:
    layout = VaultLayout.resolve("kay-test", tmp_path / "vault", tmp_path / "config")
    layout.scaffold_config()
    layout.ensure_derived()
    layout.ensure_git_files()
    install_bootstrap(layout, pack="k")
    ontology = OntologyStore(dir_=layout.ontology_dir, vault=layout.vault_root)
    ontology.load()
    graph = GraphStore.open(layout.graph_db)
    return layout, ontology, graph


def test_non_repo_vault_is_not_tracked(tmp_path: Path) -> None:
    layout, *_ = _layout(tmp_path)
    section = discovery.sync_section(layout)
    assert section.tracked is False


def test_dirty_repo_nudges(tmp_path: Path) -> None:
    layout, *_ = _layout(tmp_path)
    vault = layout.vault_root
    _git(vault, "init", "-q", "-b", "main")
    _git(vault, "config", "user.email", "t@e.com")
    _git(vault, "config", "user.name", "T")
    _git(vault, "add", "-A")
    _git(vault, "commit", "-qm", "seed")
    for i in range(6):
        (vault / f"loose{i}.md").write_text("x\n", encoding="utf-8")
    section = discovery.sync_section(layout)
    assert section.tracked is True
    assert section.clean is False
    assert section.nudge is not None and "synchronize" in section.nudge


def test_intro_includes_sync_section(tmp_path: Path) -> None:
    layout, ontology, graph = _layout(tmp_path)
    meta = MetaRouter(layout=layout, ontology=ontology, graph=graph, write_guard=WriteGuard())
    out = asyncio.run(meta.intro())
    assert out.sync is not None
    # A fresh non-repo vault is reported as not tracked, without error.
    assert out.sync.tracked is False
    # Sync mode is surfaced through intro (lean-mcp-surface D-3) — default off.
    assert out.sync.mode in ("off", "pull-only", "full")


def test_intro_reports_ahead_behind_clean_and_mode(tmp_path: Path, monkeypatch) -> None:
    layout, ontology, graph = _layout(tmp_path)
    vault = layout.vault_root
    _git(vault, "init", "-q", "-b", "main")
    _git(vault, "config", "user.email", "t@e.com")
    _git(vault, "config", "user.name", "T")
    _git(vault, "add", "-A")
    _git(vault, "commit", "-qm", "seed")
    monkeypatch.setenv("A2KAY_SYNC_MODE", "full")
    meta = MetaRouter(layout=layout, ontology=ontology, graph=graph, write_guard=WriteGuard())
    out = asyncio.run(meta.intro())
    assert out.sync is not None
    assert out.sync.tracked is True
    # ahead/behind, clean, and mode are all present (lean-mcp-surface D-3).
    assert out.sync.clean is True
    assert out.sync.ahead == 0
    assert out.sync.behind == 0
    assert out.sync.mode == "full"
