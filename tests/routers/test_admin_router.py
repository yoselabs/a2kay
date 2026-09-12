"""Tests for AdminRouter — operational verbs (audit-log spec + ADR 0022)."""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING

import pytest

from a2kay.bootstrap.install import install_bootstrap
from a2kay.core.audit_middleware import AuditEmitter
from a2kay.core.events import ChangeEvent, ChangeEventBus
from a2kay.core.layout import VaultLayout
from a2kay.core.typed_errors import NotFoundError
from a2kay.routers.admin import AdminRouter
from a2kay.routers.entity import EntityRouter
from a2kay.services.audit_store import AuditStore
from a2kay.services.graph_store import GraphStore
from a2kay.services.ontology_store import OntologyStore
from a2kay.services.validation import ValidationService

if TYPE_CHECKING:
    from pathlib import Path


def _setup(tmp_path: Path, *, events: ChangeEventBus | None = None) -> tuple[AdminRouter, EntityRouter, VaultLayout]:
    layout = VaultLayout.resolve("kay-test", tmp_path / "vault", tmp_path / "config")
    layout.scaffold_config()
    layout.ensure_derived()
    install_bootstrap(layout, pack="k")
    ontology = OntologyStore(dir_=layout.ontology_dir, vault=layout.vault_root)
    ontology.load()
    graph = GraphStore.open(layout.graph_db)
    audit = AuditStore.open(layout.audit_db)
    validation = ValidationService(schemas=ontology.schemas, ref_resolver=graph)
    emitter = AuditEmitter(store=audit, instance="kay-test")
    entity = EntityRouter(vault_root=layout.vault_root, ontology=ontology, validation=validation, graph=graph, instance="kay-test")
    admin = AdminRouter(layout=layout, ontology=ontology, graph=graph, audit=audit, events=events)
    entity.audit = emitter
    admin.audit = emitter
    return admin, entity, layout


def _run(coro):
    return asyncio.run(coro)


def test_health_reports_state(tmp_path: Path) -> None:
    admin, _, _ = _setup(tmp_path)
    health = _run(admin.health())
    assert health.dot_a2kay_present is True
    # k pack = kernel's 14 kinds (10 original + register/register_item/journal/stage)
    # + k's 3 additions (scoping_doc, profile, company) = 17.
    assert health.types_registered == 18


def test_instance_info(tmp_path: Path) -> None:
    admin, _, _ = _setup(tmp_path)
    info = _run(admin.instance_info())
    assert info.instance == "kay-test"
    assert "project" in info.types


def test_reindex_reports_counts(tmp_path: Path) -> None:
    admin, entity, _ = _setup(tmp_path)
    _run(entity.create(type_="project", id_="1", slug="p", frontmatter={"title": "P"}))
    out = _run(admin.reindex())
    assert out.nodes_after >= 1


def test_reconcile_surfaces_obsidian_created_file(tmp_path: Path) -> None:
    admin, _, layout = _setup(tmp_path)
    note = layout.vault_root / "Notes" / "idea.md"
    note.parent.mkdir(parents=True, exist_ok=True)
    note.write_text("---\nid: idea\ntype: note\n---\nbody\n", encoding="utf-8")
    out = _run(admin.reconcile())
    assert "Notes/idea.md" in out.created


def test_reconcile_publishes_change_events_for_divergences(tmp_path: Path) -> None:
    seen: list[ChangeEvent] = []
    bus = ChangeEventBus()
    bus.subscribe(seen.append)
    admin, _, layout = _setup(tmp_path, events=bus)

    note = layout.vault_root / "Notes" / "idea.md"
    note.parent.mkdir(parents=True, exist_ok=True)
    note.write_text("---\nid: idea\ntype: note\n---\nbody\n", encoding="utf-8")
    _run(admin.reconcile())

    created = [e for e in seen if e.op == "created"]
    assert any(e.type_ == "note" and e.id == "idea" and e.uri == "kay://entity/note/idea" for e in created)


def test_reconcile_without_a_bus_still_works(tmp_path: Path) -> None:
    admin, _, layout = _setup(tmp_path)  # no events bus
    note = layout.vault_root / "Notes" / "idea.md"
    note.parent.mkdir(parents=True, exist_ok=True)
    note.write_text("---\nid: idea\ntype: note\n---\nbody\n", encoding="utf-8")
    out = _run(admin.reconcile())  # publishing is a no-op, reconcile still reports
    assert "Notes/idea.md" in out.created


def test_reconcile_emits_nothing_for_orphans(tmp_path: Path) -> None:
    seen: list[ChangeEvent] = []
    bus = ChangeEventBus()
    bus.subscribe(seen.append)
    admin, _, layout = _setup(tmp_path, events=bus)

    orphan = layout.vault_root / "loose" / "thing.md"
    orphan.parent.mkdir(parents=True, exist_ok=True)
    orphan.write_text("---\nid: x\n---\nbody\n", encoding="utf-8")
    _run(admin.reconcile())

    assert seen == []


def test_audit_log_readback(tmp_path: Path) -> None:
    admin, entity, _ = _setup(tmp_path)
    _run(entity.create(type_="project", id_="1", slug="p", frontmatter={"title": "P"}))
    rows = _run(admin.audit_log(verb="entity.create"))
    assert any(r["verb"] == "entity.create" and r["result"].startswith(("ok", "warn")) for r in rows)


def test_profile_get_set(tmp_path: Path) -> None:
    admin, _, layout = _setup(tmp_path)
    with pytest.raises(NotFoundError):
        _run(admin.profile_get())
    _run(admin.profile_set(body="# Me\n\nI build things.\n", frontmatter={"title": "Robin"}))
    got = _run(admin.profile_get())
    assert got.frontmatter["title"] == "Robin"
    assert "I build things" in got.body
    assert (layout.vault_root / "Profile" / "me.md").exists()


def test_export_vault_snapshots_files(tmp_path: Path) -> None:
    admin, entity, _ = _setup(tmp_path)
    _run(entity.create(type_="project", id_="1", slug="p", frontmatter={"title": "P"}))
    out = _run(admin.export_vault(dest=str(tmp_path / "snapshot")))
    assert out.files_copied >= 1
    assert (tmp_path / "snapshot" / "Projects" / "1-p" / "README.md").exists()
    # `.a2kay/` config is excluded from the export.
    assert not (tmp_path / "snapshot" / ".a2kay").exists()
