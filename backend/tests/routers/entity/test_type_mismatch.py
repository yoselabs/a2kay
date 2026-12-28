from __future__ import annotations

from typing import TYPE_CHECKING, cast

from a2kay.core.files import frontmatter_io
from a2kay.core.files.document import Document
from a2kay.routers.graph import GraphRouter
from a2kay.services.graph.indexer import index_vault
from a2kay.services.validation import DEFAULT_SEVERITY, ValidationService
from tests._helpers import run
from tests.conftest import build_vault

if TYPE_CHECKING:
    from pathlib import Path

    from a2kay.core.vault.layout import VaultLayout
    from a2kay.routers.entity import EntityRouter
    from a2kay.services.graph.store import GraphStore


def _setup(tmp_path: Path) -> tuple[EntityRouter, GraphRouter, VaultLayout]:
    v = build_vault(tmp_path)
    layout, ontology, graph = v.layout, v.ontology, v.graph
    validation = ValidationService(schemas=ontology, ref_resolver=graph)
    entity = v.entity_router()
    graph_router = GraphRouter(graph=graph, validation=validation, vault=layout.vault_root)
    return entity, graph_router, layout


def _reconcile(entity: EntityRouter, layout: VaultLayout) -> None:
    index_vault(layout.vault_root, entity._ontology.schemas, cast("GraphStore", entity._graph), changed_only=True)


def _type_mismatches(report) -> list:
    return [f for f in report.schema_findings if f.check == "type_mismatch"]


def _set_disk_type(layout: VaultLayout, rel: str, value: str | None) -> None:
    doc = frontmatter_io.read(layout.vault_root / rel)
    fm = dict(doc.frontmatter)
    if value is None:
        fm.pop("type", None)
    else:
        fm["type"] = value
    frontmatter_io.write(layout.vault_root / rel, Document(frontmatter=fm, body=doc.body))


def test_disagreeing_type_raises_type_mismatch(tmp_path: Path) -> None:
    entity, graph, layout = _setup(tmp_path)
    run(entity.create(type_="note", title="Hello", body="hi"))
    _set_disk_type(layout, "Notes/hello.md", "project")
    _reconcile(entity, layout)

    report = run(graph.validate_vault())
    findings = _type_mismatches(report)
    assert len(findings) == 1
    assert findings[0].type == "note"
    assert "frontmatter_type=project" in findings[0].reason
    assert "path_type=note" in findings[0].reason


def test_absent_type_is_not_a_mismatch(tmp_path: Path) -> None:
    entity, graph, layout = _setup(tmp_path)
    run(entity.create(type_="note", title="Hello", body="hi"))
    _set_disk_type(layout, "Notes/hello.md", None)
    _reconcile(entity, layout)

    report = run(graph.validate_vault())
    assert _type_mismatches(report) == []


def test_agreeing_type_is_not_a_mismatch(tmp_path: Path) -> None:
    entity, graph, _ = _setup(tmp_path)
    run(entity.create(type_="note", title="Hello", body="hi"))

    report = run(graph.validate_vault())
    assert _type_mismatches(report) == []


def test_an_unindexed_edit_is_reported_once_the_index_catches_up(tmp_path: Path) -> None:
    entity, graph, layout = _setup(tmp_path)
    run(entity.create(type_="note", title="Hello", body="hi"))
    _set_disk_type(layout, "Notes/hello.md", "project")

    assert _type_mismatches(run(graph.validate_vault())) == [], "not yet indexed, so not yet reported"
    _reconcile(entity, layout)
    assert len(_type_mismatches(run(graph.validate_vault()))) == 1


def test_the_check_opens_no_file(tmp_path: Path) -> None:
    entity, graph, layout = _setup(tmp_path)
    run(entity.create(type_="note", title="Hello", body="hi"))
    _set_disk_type(layout, "Notes/hello.md", "project")
    _reconcile(entity, layout)
    (layout.vault_root / "Notes" / "hello.md").unlink()

    assert len(_type_mismatches(run(graph.validate_vault()))) == 1


def test_type_mismatch_default_severity_is_warn() -> None:
    assert DEFAULT_SEVERITY["type_mismatch"] == "warn"
