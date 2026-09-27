"""Operator work runs in services; the admin router only translates (architecture review 8).

Each test calls the service directly, with no router, which is what a job or a second
surface would do.
"""

from __future__ import annotations

import stat
import subprocess
from typing import TYPE_CHECKING

import pytest

from a2kay.core.uri import ref
from a2kay.routers.entity import EntityRouter
from a2kay.services import sync as sync_svc
from a2kay.services.files.export import copy_vault
from a2kay.services.files.store import VaultEntityStore
from a2kay.services.link_names import resync_link_names
from a2kay.services.validation import ValidationService, load_baseline
from a2kay.wire.models import SyncResult
from tests._helpers import run
from tests.conftest import build_vault

if TYPE_CHECKING:
    from pathlib import Path


def test_seed_baseline_records_every_current_block_violation(tmp_path: Path) -> None:
    v = build_vault(tmp_path)
    vault = v.layout.vault_root
    (vault / "Notes").mkdir(parents=True, exist_ok=True)
    (vault / "Notes" / "broken.md").write_text("---\ntype: note\ntitle: [unclosed\n---\n", encoding="utf-8")
    (vault / "Notes" / "fine.md").write_text("---\ntype: note\ntitle: Fine\n---\n", encoding="utf-8")
    validation = ValidationService(schemas=v.ontology, ref_resolver=v.graph)

    path = v.layout.validation_baseline
    mapping = validation.seed_baseline(vault, path)

    assert mapping == {"Notes/broken.md": ["frontmatter_parse"]}
    assert load_baseline(path) == {"Notes/broken.md": ("frontmatter_parse",)}


def test_resync_link_names_rewrites_a_stale_display_name(tmp_path: Path) -> None:
    v = build_vault(tmp_path)
    validation = ValidationService(schemas=v.ontology, ref_resolver=v.graph)
    entity = EntityRouter(vault_root=v.layout.vault_root, ontology=v.ontology, validation=validation, graph=v.graph, instance="kay-test")
    run(entity.create(type_="project", id_="199", slug="solo", frontmatter={"title": "Acme Rollout"}))
    run(entity.create(type_="note", slug="n1", frontmatter={"title": "N"}, body="See [[project/199|Old Name]].\n"))
    store = VaultEntityStore(vault_root=v.layout.vault_root, ontology=v.ontology, validation=validation, graph=v.graph, instance="kay-test")

    out = run(resync_link_names(store, v.graph, v.ontology.schemas, v.layout.vault_root))

    assert (out.links_updated, out.skipped_non_entity) == (1, 0)
    assert out.changed == [ref("note", "n1")]
    assert "[[project/199|Acme Rollout]]" in (v.layout.vault_root / "Notes" / "n1.md").read_text(encoding="utf-8")


def test_copy_vault_leaves_out_a2kay_config(tmp_path: Path) -> None:
    v = build_vault(tmp_path)
    vault = v.layout.vault_root
    (vault / "Notes").mkdir(parents=True, exist_ok=True)
    (vault / "Notes" / "robin.md").write_text("---\ntype: note\n---\nRobin Vale.\n", encoding="utf-8")

    count = copy_vault(v.layout, tmp_path / "snapshot")

    assert (tmp_path / "snapshot" / "Notes" / "robin.md").exists()
    assert not (tmp_path / "snapshot" / ".a2kay").exists()
    assert count == sum(1 for p in (tmp_path / "snapshot").rglob("*") if p.is_file())


@pytest.mark.git
def test_install_precommit_hook_writes_an_executable_hook(tmp_path: Path) -> None:
    vault = tmp_path / "vault"
    vault.mkdir()
    subprocess.run(["git", "-C", str(vault), "init", "-q"], check=True)

    hook = sync_svc.install_precommit_hook(vault)

    assert hook == vault / ".git" / "hooks" / "pre-commit"
    assert "a2kay.cli.precommit" in hook.read_text(encoding="utf-8")
    assert hook.stat().st_mode & stat.S_IXUSR


@pytest.mark.git
def test_a_disabled_sync_answers_in_the_wire_model(tmp_path: Path) -> None:
    v = build_vault(tmp_path)
    subprocess.run(["git", "-C", str(v.layout.vault_root), "init", "-q"], check=True)

    async def reconcile() -> None:
        return None

    out = run(
        sync_svc.synchronize(
            v.layout.vault_root,
            mode="off",
            schemas=v.ontology.schemas,
            graph=v.graph,
            reconcile=reconcile,
            write_guard=_NullGuard(),
        ),
    )

    assert type(out) is SyncResult
    assert out.disabled


class _NullGuard:
    async def __aenter__(self) -> None:
        return None

    async def __aexit__(self, *_: object) -> None:
        return None
