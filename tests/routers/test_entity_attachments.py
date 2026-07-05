"""Tests for entity.upload / download — attachment pipeline (ADR 0021/0022)."""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest
from openpyxl import Workbook

from a2kay.bootstrap.install import install_bootstrap
from a2kay.core.layout import VaultLayout
from a2kay.core.typed_errors import NoAttachmentError, UploadModeError
from a2kay.routers.entity import EntityRouter
from a2kay.services.graph_store import GraphStore
from a2kay.services.ontology_store import OntologyStore
from a2kay.services.validation import ValidationService


def _setup(tmp_path: Path) -> tuple[EntityRouter, VaultLayout]:
    layout = VaultLayout.resolve("kay-test", tmp_path / "vault", tmp_path / "config")
    layout.scaffold_config()
    layout.ensure_derived()
    install_bootstrap(layout)
    ontology = OntologyStore(dir_=layout.ontology_dir, vault=layout.vault_root)
    ontology.load()
    graph = GraphStore.open(layout.graph_db)
    validation = ValidationService(schemas=ontology.schemas, ref_resolver=graph)
    router = EntityRouter(vault_root=layout.vault_root, ontology=ontology, validation=validation, graph=graph, instance="kay-test")
    return router, layout


def _run(coro):
    return asyncio.run(coro)


def _xlsx_bytes(tmp_path: Path) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.append(["name", "value"])
    ws.append(["alpha", 42])
    p = tmp_path / "_fixture.xlsx"
    wb.save(p)
    return p.read_bytes()


def _project(router: EntityRouter) -> None:
    _run(router.create(entity_type="project", id="136", slug="a2kay", frontmatter={"title": "a2kay"}))


def test_upload_inline_bytes_creates_binary_and_stub(tmp_path: Path) -> None:
    router, layout = _setup(tmp_path)
    _project(router)
    out = _run(
        router.upload(
            parent_type="project",
            parent_id="136",
            filename="estimate.xlsx",
            attachment_role="source",
            file=_xlsx_bytes(tmp_path),
        ),
    )
    vault = layout.vault_root
    assert (vault / "Projects" / "136-a2kay" / "raw" / "estimate.xlsx").exists()
    stub = vault / "Projects" / "136-a2kay" / "raw-md" / "estimate.md"
    assert stub.exists()
    assert out.type == "raw_signal"
    assert out.engine.startswith(("markitdown@", "openpyxl@"))
    # Stub frontmatter records the conversion block.
    text = stub.read_text(encoding="utf-8")
    assert "attachment_role: source" in text
    assert "conversion:" in text


def test_upload_local_path_copies_original(tmp_path: Path) -> None:
    router, layout = _setup(tmp_path)
    _project(router)
    src = tmp_path / "downloads" / "deck.xlsx"
    src.parent.mkdir(parents=True)
    src.write_bytes(_xlsx_bytes(tmp_path))
    _run(router.upload(parent_type="project", parent_id="136", attachment_role="export", path=str(src)))
    vault = layout.vault_root
    assert (vault / "Projects" / "136-a2kay" / "artifacts" / "deck.xlsx").exists()
    assert (vault / "Projects" / "136-a2kay" / "artifacts-md" / "deck.md").exists()
    # Original is left untouched (copy, not move).
    assert src.exists()


def test_upload_both_modes_rejected(tmp_path: Path) -> None:
    router, _ = _setup(tmp_path)
    _project(router)
    with pytest.raises(UploadModeError) as exc:
        _run(router.upload(parent_type="project", parent_id="136", filename="x.xlsx", file=b"x", path="/tmp/x.xlsx"))
    assert exc.value.details["reason"] == "upload_mode_ambiguous"


def test_upload_neither_mode_rejected(tmp_path: Path) -> None:
    router, _ = _setup(tmp_path)
    _project(router)
    with pytest.raises(UploadModeError):
        _run(router.upload(parent_type="project", parent_id="136", filename="x.xlsx"))


def test_download_returns_bytes(tmp_path: Path) -> None:
    router, _ = _setup(tmp_path)
    _project(router)
    data = _xlsx_bytes(tmp_path)
    _run(router.upload(parent_type="project", parent_id="136", filename="estimate.xlsx", attachment_role="source", file=data))
    out = _run(router.download(entity_type="raw_signal", id="estimate"))
    assert out.filename == "estimate.xlsx"
    assert out.bytes == data


def test_download_without_attachment_errors(tmp_path: Path) -> None:
    router, _ = _setup(tmp_path)
    _project(router)
    with pytest.raises(NoAttachmentError):
        _run(router.download(entity_type="project", id="136"))


def test_source_stub_body_edit_warns(tmp_path: Path) -> None:
    router, _ = _setup(tmp_path)
    _project(router)
    _run(
        router.upload(
            parent_type="project",
            parent_id="136",
            filename="estimate.xlsx",
            attachment_role="source",
            file=_xlsx_bytes(tmp_path),
        ),
    )
    out = _run(router.update(entity_type="raw_signal", id="estimate", body="hand-edited\n"))
    assert "source_stub_body_edited" in out.warnings
