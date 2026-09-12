"""admin.install_precommit_hook + the gate entrypoint the hook invokes (D-4).

The hook is a POSIX-sh script written into ``.git/hooks/pre-commit`` (executable)
that shells to the a2kay gate entrypoint over the staged files, exiting non-zero on
a new block-severity violation. Installing is explicit; a2kay never writes into
``.git/`` otherwise.
"""

from __future__ import annotations

import asyncio
import os
import stat
import subprocess
from typing import TYPE_CHECKING

import pytest

from a2kay.bootstrap.install import install_bootstrap
from a2kay.cli import precommit
from a2kay.core.layout import VaultLayout
from a2kay.routers.admin import AdminRouter
from a2kay.services.graph_store import GraphStore
from a2kay.services.ontology_store import OntologyStore
from a2kay.services.validation import ValidationService

if TYPE_CHECKING:
    from pathlib import Path

pytestmark = pytest.mark.git


def _git(cwd: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["git", "-C", str(cwd), *args], capture_output=True, text=True, check=False)


def _setup(tmp_path: Path) -> tuple[AdminRouter, VaultLayout]:
    vault = tmp_path / "vault"
    layout = VaultLayout.resolve("kay-test", vault, tmp_path / "config")
    layout.scaffold_config()
    layout.ensure_derived()
    layout.ensure_git_files()
    install_bootstrap(layout, pack="k")
    ontology = OntologyStore(dir_=layout.ontology_dir, vault=layout.vault_root)
    ontology.load()
    graph = GraphStore.open(layout.graph_db)
    validation = ValidationService(schemas=ontology.schemas, ref_resolver=graph, baseline_path=layout.dot_a2kay / "validation-baseline.yml")
    admin = AdminRouter(layout=layout, ontology=ontology, graph=graph, validation=validation)
    _git(vault, "init", "-q", "-b", "main")
    _git(vault, "config", "user.email", "t@e.com")
    _git(vault, "config", "user.name", "T")
    return admin, layout


def test_install_precommit_hook_writes_executable_posix_script(tmp_path: Path) -> None:
    admin, layout = _setup(tmp_path)
    res = asyncio.run(admin.install_precommit_hook())
    hook = layout.vault_root / ".git" / "hooks" / "pre-commit"
    assert res.installed is True
    assert hook.exists()
    text = hook.read_text(encoding="utf-8")
    assert text.startswith("#!/bin/sh")
    # Smoke: the script references the a2kay gate entrypoint.
    assert "a2kay.cli.precommit" in text
    # Executable bit set for owner.
    assert hook.stat().st_mode & stat.S_IXUSR


def test_precommit_entrypoint_exits_nonzero_on_new_violation(tmp_path: Path) -> None:
    _admin, layout = _setup(tmp_path)
    vault = layout.vault_root
    rotten = vault / "Notes" / "rotten.md"
    rotten.parent.mkdir(parents=True, exist_ok=True)
    rotten.write_text("---\ntype: note\ntitle: [broken\n", encoding="utf-8")  # frontmatter_parse block
    _git(vault, "add", "Notes/rotten.md")
    rc = precommit.main(vault_root=vault, config_root=layout.config_root, instance="kay-test")
    assert rc != 0


def test_precommit_entrypoint_does_not_see_refs_without_a_resolver(tmp_path: Path) -> None:
    """The hook builds its own ValidationService with NO graph, so `broken_ref` is
    unreachable from it — a dangling wikilink passes the hook today.

    Not an oversight to fix by opening the graph here: sidecar stores open only in
    `build_components` (test_composition_root), and a running `serve` already holds
    those handles, so a hook that opened them would collide with the daemon. The
    ref gate therefore lives on `admin.sync`, which runs in-process with the graph
    already injected. Tracked as a known hole (see the broken-ref gate bead).
    """
    _admin, layout = _setup(tmp_path)
    vault = layout.vault_root
    note = vault / "Notes" / "dangling.md"
    note.parent.mkdir(parents=True, exist_ok=True)
    note.write_text("---\ntype: note\ntitle: Fine\n---\nSee [[project/999]].\n", encoding="utf-8")
    _git(vault, "add", "Notes/dangling.md")
    rc = precommit.main(vault_root=vault, config_root=layout.config_root, instance="kay-test")
    assert rc == 0


def test_precommit_entrypoint_passes_when_clean(tmp_path: Path) -> None:
    _admin, layout = _setup(tmp_path)
    vault = layout.vault_root
    good = vault / "Notes" / "ok.md"
    good.parent.mkdir(parents=True, exist_ok=True)
    good.write_text("---\ntype: note\ntitle: Fine\n---\nbody\n", encoding="utf-8")
    _git(vault, "add", "Notes/ok.md")
    rc = precommit.main(vault_root=vault, config_root=layout.config_root, instance="kay-test")
    assert rc == 0


def test_installed_hook_aborts_commit_end_to_end(tmp_path: Path) -> None:
    admin, layout = _setup(tmp_path)
    vault = layout.vault_root
    asyncio.run(admin.install_precommit_hook())
    rotten = vault / "Notes" / "rotten.md"
    rotten.parent.mkdir(parents=True, exist_ok=True)
    rotten.write_text("---\ntype: note\ntitle: [broken\n", encoding="utf-8")
    _git(vault, "add", "Notes/rotten.md")
    env = dict(os.environ)
    env["A2KAY_VAULT"] = str(vault)
    env["A2KAY_CONFIG"] = str(layout.config_root)
    env["A2KAY_INSTANCE"] = "kay-test"
    proc = subprocess.run(
        ["git", "-C", str(vault), "commit", "-m", "should be blocked"],
        capture_output=True,
        text=True,
        env=env,
        check=False,
    )
    assert proc.returncode != 0  # hook aborted the commit
    # No commit landed (repo has no HEAD yet).
    assert _git(vault, "rev-parse", "--verify", "HEAD").returncode != 0
