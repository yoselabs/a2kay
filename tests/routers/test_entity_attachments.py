"""Tests for entity.download over first-class raw attachments (entity-attachments).

The ``upload`` verb is removed (ADR 0033): a raw attachment now rides in on
``entity.create(file_path=...)`` and its body is filled by projection
(attachment-projection), not an in-process upload stub. These tests cover the
download path over that first-class attachment model.

The inline ``file: bytes`` param these tests originally drove is gone
(attachment-ingestion §1) — ``_drop`` writes the fixture bytes to a real file so
the server-reads-a-path ingress is what is exercised.
"""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING

import pytest
from openpyxl import Workbook

from a2kay.bootstrap.install import install_bootstrap
from a2kay.core.layout import VaultLayout
from a2kay.core.typed_errors import NoAttachmentError
from a2kay.routers.entity import EntityRouter
from a2kay.services.graph_store import GraphStore
from a2kay.services.ontology_store import OntologyStore
from a2kay.services.validation import ValidationService

if TYPE_CHECKING:
    from pathlib import Path


def _setup(tmp_path: Path) -> tuple[EntityRouter, VaultLayout]:
    layout = VaultLayout.resolve("kay-test", tmp_path / "vault", tmp_path / "config")
    layout.scaffold_config()
    layout.ensure_derived()
    install_bootstrap(layout, pack="k")
    ontology = OntologyStore(dir_=layout.ontology_dir, vault=layout.vault_root)
    ontology.load()
    graph = GraphStore.open(layout.graph_db)
    validation = ValidationService(schemas=ontology.schemas, ref_resolver=graph)
    router = EntityRouter(vault_root=layout.vault_root, ontology=ontology, validation=validation, graph=graph, instance="kay-test")
    return router, layout


def _run(coro):
    return asyncio.run(coro)


def _drop(tmp_path: Path, name: str, data: bytes) -> str:
    """Write ``data`` to a real file named ``name`` and return its path.

    Bytes now reach the vault only via a path the server reads itself, so fixtures
    that used to be passed inline are staged on disk first.
    """
    p = tmp_path / "_ingest" / name
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(data)
    return str(p)


def _xlsx_bytes(tmp_path: Path) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.append(["name", "value"])
    ws.append(["alpha", 42])
    p = tmp_path / "_fixture.xlsx"
    wb.save(p)
    return p.read_bytes()


def _project(router: EntityRouter) -> None:
    _run(router.create(type_="project", id_="136", slug="a2kay", frontmatter={"title": "a2kay"}))


def test_create_with_inline_attachment_stores_it(tmp_path: Path) -> None:
    router, layout = _setup(tmp_path)
    data = _xlsx_bytes(tmp_path)
    _run(
        router.create(
            type_="project",
            id_="136",
            slug="a2kay",
            frontmatter={"title": "a2kay"},
            file_path=_drop(tmp_path, "estimate.xlsx", data),
        ),
    )
    stored = layout.vault_root / "Projects" / "136-a2kay" / "attachments" / "estimate.xlsx"
    assert stored.exists()
    assert stored.read_bytes() == data


def test_download_returns_bytes(tmp_path: Path) -> None:
    router, _ = _setup(tmp_path)
    data = _xlsx_bytes(tmp_path)
    _run(
        router.create(
            type_="project",
            id_="136",
            slug="a2kay",
            frontmatter={"title": "a2kay"},
            file_path=_drop(tmp_path, "estimate.xlsx", data),
        ),
    )
    out = _run(router.download(type_="project", id_="136", name="estimate.xlsx"))
    assert out.name == "estimate.xlsx"
    assert out.bytes == data


def test_download_without_attachment_errors(tmp_path: Path) -> None:
    router, _ = _setup(tmp_path)
    _project(router)
    with pytest.raises(NoAttachmentError):
        _run(router.download(type_="project", id_="136"))


# --- mark-pending on projecting ingest (attachment-projection D-3) -----------


def _html_bytes() -> bytes:
    return b"<html><body><h1>Deck</h1><p>hello</p></body></html>"


def _read_fm(router: EntityRouter, type_: str, id_: str) -> dict:
    return _run(router.read(type_=type_, id_=id_)).frontmatter


def test_create_projecting_kind_with_source_attachment_marks_pending(tmp_path: Path) -> None:
    router, _ = _setup(tmp_path)
    _project(router)
    out = _run(
        router.create(
            type_="artifact",
            slug="deck",
            parent="136",
            frontmatter={"parent": "136", "title": "Deck"},
            file_path=_drop(tmp_path, "deck.html", _html_bytes()),
            attachment_role="source",
        ),
    )
    fm = _read_fm(router, "artifact", out.id or "deck")
    assert fm.get("projection_status") == "pending"
    # No conversion ran inline: the body has no converted markdown / managed region.
    body = _run(router.read(type_="artifact", id_=out.id or "deck")).body
    assert "a2kay:projection" not in body


def test_non_projecting_kind_attachment_gets_no_status(tmp_path: Path) -> None:
    router, _ = _setup(tmp_path)
    _run(
        router.create(
            type_="project",
            id_="136",
            slug="a2kay",
            frontmatter={"title": "a2kay"},
            file_path=_drop(tmp_path, "deck.html", _html_bytes()),
            attachment_role="source",
        ),
    )
    fm = _read_fm(router, "project", "136")
    assert "projection_status" not in fm


def test_update_without_new_attachment_does_not_remark_pending(tmp_path: Path) -> None:
    router, _ = _setup(tmp_path)
    _project(router)
    _run(
        router.create(
            type_="artifact",
            slug="deck",
            parent="136",
            frontmatter={"parent": "136", "title": "Deck"},
            file_path=_drop(tmp_path, "deck.html", _html_bytes()),
            attachment_role="source",
        ),
    )
    # Simulate projection having completed: flip status to done.
    _run(router.update(type_="artifact", id_="deck", frontmatter={"projection_status": "done"}))
    assert _read_fm(router, "artifact", "deck")["projection_status"] == "done"
    # A body-only update (no new source attachment) must NOT re-mark pending.
    _run(router.update(type_="artifact", id_="deck", body="hand-written note\n"))
    assert _read_fm(router, "artifact", "deck")["projection_status"] == "done"


def test_update_with_new_source_attachment_remarks_pending(tmp_path: Path) -> None:
    router, _ = _setup(tmp_path)
    _project(router)
    _run(
        router.create(
            type_="artifact",
            slug="deck",
            parent="136",
            frontmatter={"parent": "136", "title": "Deck"},
            file_path=_drop(tmp_path, "deck.html", _html_bytes()),
            attachment_role="source",
        ),
    )
    _run(router.update(type_="artifact", id_="deck", frontmatter={"projection_status": "done"}))
    # A replacement source attachment re-marks pending (D3 open-question: yes).
    _run(
        router.update(
            type_="artifact",
            id_="deck",
            file_path=_drop(tmp_path, "deck-v2.html", b"<html><body>v2</body></html>"),
            attachment_role="source",
        ),
    )
    assert _read_fm(router, "artifact", "deck")["projection_status"] == "pending"
