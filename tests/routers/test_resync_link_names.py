"""Change 5 (id-link-format): name-resync verb + validate_vault id-mismatch finding."""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING

from a2kay.bootstrap.install import install_bootstrap
from a2kay.core.layout import VaultLayout
from a2kay.routers.admin import AdminRouter
from a2kay.routers.entity import EntityRouter
from a2kay.routers.graph import GraphRouter
from a2kay.services.graph_store import GraphStore
from a2kay.services.ontology_store import OntologyStore
from a2kay.services.validation import ValidationService

if TYPE_CHECKING:
    from pathlib import Path


def _setup(tmp_path: Path) -> tuple[AdminRouter, EntityRouter, GraphRouter, VaultLayout]:
    layout = VaultLayout.resolve("kay-test", tmp_path / "vault", tmp_path / "config")
    layout.scaffold_config()
    layout.ensure_derived()
    install_bootstrap(layout, pack="k")
    ontology = OntologyStore(dir_=layout.ontology_dir, vault=layout.vault_root)
    ontology.load()
    graph = GraphStore.open(layout.graph_db)
    validation = ValidationService(schemas=ontology.schemas, ref_resolver=graph)
    entity = EntityRouter(vault_root=layout.vault_root, ontology=ontology, validation=validation, graph=graph, instance="kay-test")
    admin = AdminRouter(layout=layout, ontology=ontology, graph=graph, audit=None, events=None)
    graph_router = GraphRouter(graph=graph, validation=validation, vault=layout.vault_root)
    return admin, entity, graph_router, layout


def _run(coro):
    return asyncio.run(coro)


def test_resync_updates_stale_display_name(tmp_path: Path) -> None:
    admin, entity, _, layout = _setup(tmp_path)
    _run(entity.create(type_="project", id_="199", slug="solo", frontmatter={"title": "Real Title"}))
    _run(entity.create(type_="note", slug="n1", frontmatter={"title": "N"}, body="See [[project/199|Stale]] here.\n"))
    _run(admin.reindex())

    result = _run(admin.resync_link_names())
    assert result.links_updated == 1
    assert result.files_changed == 1
    body = (layout.vault_root / "Notes" / "n1.md").read_text(encoding="utf-8")
    assert "[[project/199|Real Title]]" in body
    assert "Stale" not in body


def test_resync_is_idempotent(tmp_path: Path) -> None:
    admin, entity, _, _ = _setup(tmp_path)
    _run(entity.create(type_="project", id_="199", slug="solo", frontmatter={"title": "Real Title"}))
    _run(entity.create(type_="note", slug="n1", frontmatter={"title": "N"}, body="See [[project/199|Real Title]].\n"))
    _run(admin.reindex())

    result = _run(admin.resync_link_names())
    assert result.links_updated == 0  # already in sync → nothing rewritten


def test_resync_leaves_anchor_untouched(tmp_path: Path) -> None:
    admin, entity, _, layout = _setup(tmp_path)
    _run(entity.create(type_="project", id_="199", slug="solo", frontmatter={"title": "Real Title"}))
    _run(entity.create(type_="note", slug="n1", frontmatter={"title": "N"}, body="[[project/199|Whatever]]\n"))
    _run(admin.reindex())
    _run(admin.resync_link_names())
    body = (layout.vault_root / "Notes" / "n1.md").read_text(encoding="utf-8")
    assert "project/199" in body  # anchor preserved


def test_validate_vault_reports_id_mismatch(tmp_path: Path) -> None:
    admin, _, graph_router, layout = _setup(tmp_path)
    # A file whose frontmatter id (152) disagrees with its path-captured id (153).
    proj = layout.vault_root / "Projects" / "153-x" / "README.md"
    proj.parent.mkdir(parents=True, exist_ok=True)
    proj.write_text("---\nid: '152'\ntype: project\ntitle: X\n---\n", encoding="utf-8")
    _run(admin.reindex())

    report = _run(graph_router.validate_vault())
    id_findings = [f for f in report.schema_findings if f.check == "id_mismatch"]
    assert len(id_findings) == 1
    assert "152" in id_findings[0].reason
    assert "153" in id_findings[0].reason
    assert id_findings[0].severity == "warn"


def test_validate_vault_no_mismatch_when_ids_agree(tmp_path: Path) -> None:
    admin, entity, graph_router, _ = _setup(tmp_path)
    _run(entity.create(type_="project", id_="136", slug="a2kay", frontmatter={"title": "a2kay"}))
    _run(admin.reindex())
    report = _run(graph_router.validate_vault())
    assert [f for f in report.schema_findings if f.check == "id_mismatch"] == []
