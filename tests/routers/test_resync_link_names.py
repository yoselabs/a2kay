"""Change 5 (id-link-format): name-resync verb + validate_vault id-mismatch finding."""

from __future__ import annotations

from typing import TYPE_CHECKING

from a2kay.routers.admin import AdminRouter
from a2kay.routers.entity import EntityRouter
from a2kay.routers.graph import GraphRouter
from a2kay.services.validation import ValidationService
from tests._helpers import run
from tests.conftest import build_vault

if TYPE_CHECKING:
    from pathlib import Path

    from a2kay.core.layout import VaultLayout


def _setup(tmp_path: Path) -> tuple[AdminRouter, EntityRouter, GraphRouter, VaultLayout]:
    v = build_vault(tmp_path)
    layout, ontology, graph = v.layout, v.ontology, v.graph
    validation = ValidationService(schemas=ontology.schemas, ref_resolver=graph)
    entity = EntityRouter(vault_root=layout.vault_root, ontology=ontology, validation=validation, graph=graph, instance="kay-test")
    admin = AdminRouter(layout=layout, ontology=ontology, graph=graph, audit=None, events=None)
    graph_router = GraphRouter(graph=graph, validation=validation, vault=layout.vault_root)
    return admin, entity, graph_router, layout


def test_resync_updates_stale_display_name(tmp_path: Path) -> None:
    admin, entity, _, layout = _setup(tmp_path)
    run(entity.create(type_="project", id_="199", slug="solo", frontmatter={"title": "Real Title"}))
    run(entity.create(type_="note", slug="n1", frontmatter={"title": "N"}, body="See [[project/199|Stale]] here.\n"))
    run(admin.reindex())

    result = run(admin.resync_link_names())
    assert result.links_updated == 1
    assert result.files_changed == 1
    body = (layout.vault_root / "Notes" / "n1.md").read_text(encoding="utf-8")
    assert "[[project/199|Real Title]]" in body
    assert "Stale" not in body


def test_resync_is_idempotent(tmp_path: Path) -> None:
    admin, entity, _, _ = _setup(tmp_path)
    run(entity.create(type_="project", id_="199", slug="solo", frontmatter={"title": "Real Title"}))
    run(entity.create(type_="note", slug="n1", frontmatter={"title": "N"}, body="See [[project/199|Real Title]].\n"))
    run(admin.reindex())

    result = run(admin.resync_link_names())
    assert result.links_updated == 0  # already in sync → nothing rewritten


def test_resync_leaves_anchor_untouched(tmp_path: Path) -> None:
    admin, entity, _, layout = _setup(tmp_path)
    run(entity.create(type_="project", id_="199", slug="solo", frontmatter={"title": "Real Title"}))
    run(entity.create(type_="note", slug="n1", frontmatter={"title": "N"}, body="[[project/199|Whatever]]\n"))
    run(admin.reindex())
    run(admin.resync_link_names())
    body = (layout.vault_root / "Notes" / "n1.md").read_text(encoding="utf-8")
    assert "project/199" in body  # anchor preserved


def test_validate_vault_reports_id_mismatch(tmp_path: Path) -> None:
    admin, _, graph_router, layout = _setup(tmp_path)
    # A file whose frontmatter id (152) disagrees with its path-captured id (153).
    proj = layout.vault_root / "Projects" / "153-x" / "README.md"
    proj.parent.mkdir(parents=True, exist_ok=True)
    proj.write_text("---\nid: '152'\ntype: project\ntitle: X\n---\n", encoding="utf-8")
    run(admin.reindex())

    report = run(graph_router.validate_vault())
    id_findings = [f for f in report.schema_findings if f.check == "id_mismatch"]
    assert len(id_findings) == 1
    assert "152" in id_findings[0].reason
    assert "153" in id_findings[0].reason
    assert id_findings[0].severity == "warn"


def test_validate_vault_no_mismatch_when_ids_agree(tmp_path: Path) -> None:
    admin, entity, graph_router, _ = _setup(tmp_path)
    run(entity.create(type_="project", id_="136", slug="a2kay", frontmatter={"title": "a2kay"}))
    run(admin.reindex())
    report = run(graph_router.validate_vault())
    assert [f for f in report.schema_findings if f.check == "id_mismatch"] == []


def test_resync_leaves_a_code_span_example_alone(tmp_path: Path) -> None:
    # A [[anchor|name]] inside `code` or a fence is documentation of the syntax, not a link.
    admin, entity, _, layout = _setup(tmp_path)
    run(entity.create(type_="project", id_="199", slug="solo", frontmatter={"title": "Real Title"}))
    body = "Write `[[project/199|Stale]]` to link.\n\n```\n[[project/199|Stale]]\n```\n\nLive: [[project/199|Stale]]\n"
    run(entity.create(type_="note", slug="n1", frontmatter={"title": "N"}, body=body))
    run(admin.reindex())

    result = run(admin.resync_link_names())
    assert result.links_updated == 1  # only the prose link, not the two examples
    text = (layout.vault_root / "Notes" / "n1.md").read_text(encoding="utf-8")
    assert text.count("[[project/199|Stale]]") == 2  # both examples preserved verbatim
    assert "Live: [[project/199|Real Title]]" in text
