"""OKF ``type_mismatch`` consistency check (okf-type-rename, validation-service delta).

Mirrors ``id_mismatch``: when an entity's frontmatter ``type:`` disagrees with its
path-inferred type, ``validate_vault`` raises a ``type_mismatch`` finding (path
wins). An absent ``type:`` is not an error (the path is authoritative); an agreeing
``type:`` is silent. Default severity matches ``id_mismatch`` (warn).
"""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING

from a2kay.bootstrap.install import install_bootstrap
from a2kay.core import frontmatter_io
from a2kay.core.frontmatter_io import Document
from a2kay.core.layout import VaultLayout
from a2kay.routers.entity import EntityRouter
from a2kay.routers.graph import GraphRouter
from a2kay.services.graph_store import GraphStore
from a2kay.services.ontology_store import OntologyStore
from a2kay.services.validation import DEFAULT_SEVERITY, ValidationService

if TYPE_CHECKING:
    from pathlib import Path


def _setup(tmp_path: Path) -> tuple[EntityRouter, GraphRouter, VaultLayout]:
    layout = VaultLayout.resolve("kay-test", tmp_path / "vault", tmp_path / "config")
    layout.scaffold_config()
    layout.ensure_derived()
    install_bootstrap(layout, pack="k")
    ontology = OntologyStore(dir_=layout.ontology_dir, vault=layout.vault_root)
    ontology.load()
    graph = GraphStore.open(layout.graph_db)
    validation = ValidationService(schemas=ontology.schemas, ref_resolver=graph)
    entity = EntityRouter(vault_root=layout.vault_root, ontology=ontology, validation=validation, graph=graph, instance="kay-test")
    graph_router = GraphRouter(graph=graph, validation=validation, vault=layout.vault_root)
    return entity, graph_router, layout


def _run(coro):
    return asyncio.run(coro)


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
    _run(entity.create(type_="note", slug="hello", body="hi"))
    # The create indexed the node; corrupt the declared type on disk. The check
    # re-reads frontmatter from disk, so it sees the disagreement without a reindex.
    _set_disk_type(layout, "Notes/hello.md", "project")  # disagrees with the path (note)

    report = _run(graph.validate_vault())
    findings = _type_mismatches(report)
    assert len(findings) == 1
    assert findings[0].type == "note"  # the PATH-inferred type wins
    assert "frontmatter_type=project" in findings[0].reason
    assert "path_type=note" in findings[0].reason


def test_absent_type_is_not_a_mismatch(tmp_path: Path) -> None:
    entity, graph, layout = _setup(tmp_path)
    _run(entity.create(type_="note", slug="hello", body="hi"))
    _set_disk_type(layout, "Notes/hello.md", None)  # no declared type

    report = _run(graph.validate_vault())
    assert _type_mismatches(report) == []


def test_agreeing_type_is_not_a_mismatch(tmp_path: Path) -> None:
    entity, graph, _ = _setup(tmp_path)
    _run(entity.create(type_="note", slug="hello", body="hi"))  # create persists type: note

    report = _run(graph.validate_vault())
    assert _type_mismatches(report) == []


def test_type_mismatch_default_severity_matches_id_mismatch() -> None:
    assert DEFAULT_SEVERITY["type_mismatch"] == DEFAULT_SEVERITY["id_mismatch"]
