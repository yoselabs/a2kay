"""Tests for entity.attachment over first-class raw attachments (entity-attachments).

The ``upload`` verb is removed (ADR 0033): a raw attachment now rides in on
``entity.create(attach=...)`` and its body is filled by projection
(attachment-projection), not an in-process upload stub. These tests cover the
attachment read path over that first-class attachment model.

The inline ``file: bytes`` param these tests originally drove is gone
(attachment-ingestion §1) — ``_drop`` writes the fixture bytes to a real file so
the server-reads-a-path ingress is what is exercised.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from openpyxl import Workbook

from a2kay.core.typed_errors import NoAttachmentError
from a2kay.routers.entity import EntityRouter
from a2kay.services.validation import ValidationService
from a2kay.wire.models import Attach
from tests._helpers import run
from tests.conftest import build_vault

if TYPE_CHECKING:
    from pathlib import Path

    from a2kay.core.layout import VaultLayout


def _setup(tmp_path: Path) -> tuple[EntityRouter, VaultLayout]:
    v = build_vault(tmp_path)
    layout, ontology, graph = v.layout, v.ontology, v.graph
    validation = ValidationService(schemas=ontology, ref_resolver=graph)
    router = EntityRouter(vault_root=layout.vault_root, ontology=ontology, validation=validation, graph=graph, instance="kay-test")
    return router, layout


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
    assert ws is not None
    ws.append(["name", "value"])
    ws.append(["alpha", 42])
    p = tmp_path / "_fixture.xlsx"
    wb.save(p)
    return p.read_bytes()


def _project(router: EntityRouter) -> None:
    run(router.create(type_="project", id_="136", title="a2kay"))


def test_create_with_inline_attachment_stores_it(tmp_path: Path) -> None:
    router, layout = _setup(tmp_path)
    data = _xlsx_bytes(tmp_path)
    run(
        router.create(
            type_="project",
            id_="136",
            title="a2kay",
            attach=Attach(local_file=_drop(tmp_path, "estimate.xlsx", data)),
        ),
    )
    stored = layout.vault_root / "Projects" / "136-a2kay" / "attachments" / "estimate.xlsx"
    assert stored.exists()
    assert stored.read_bytes() == data


def test_attachment_returns_bytes(tmp_path: Path) -> None:
    router, _ = _setup(tmp_path)
    data = _xlsx_bytes(tmp_path)
    run(
        router.create(
            type_="project",
            id_="136",
            title="a2kay",
            attach=Attach(local_file=_drop(tmp_path, "estimate.xlsx", data)),
        ),
    )
    out = run(router.attachment(ref="project/136", name="estimate.xlsx"))
    assert out.name == "estimate.xlsx"
    assert out.bytes == data


def test_attachment_without_one_errors(tmp_path: Path) -> None:
    router, _ = _setup(tmp_path)
    _project(router)
    with pytest.raises(NoAttachmentError):
        run(router.attachment(ref="project/136"))


# --- mark-pending on projecting ingest (attachment-projection D-3) -----------


def _html_bytes() -> bytes:
    return b"<html><body><h1>Deck</h1><p>hello</p></body></html>"


def _projection_status(router: EntityRouter, ref: str) -> str | None:
    projection = run(router.read(ref=ref)).meta.projection
    return None if projection is None else projection.status


def _version(router: EntityRouter, ref: str) -> str:
    return run(router.read(ref=ref)).meta.version


def test_create_projecting_kind_with_source_attachment_marks_pending(tmp_path: Path) -> None:
    router, _ = _setup(tmp_path)
    _project(router)
    out = run(
        router.create(
            type_="artifact",
            title="Deck",
            parent="project/136",
            attach=Attach(local_file=_drop(tmp_path, "deck.html", _html_bytes()), role="source"),
        ),
    )
    assert out.ref == "artifact/deck"
    assert _projection_status(router, out.ref) == "pending"
    # No conversion ran inline: the body has no converted markdown / managed region.
    body = run(router.read(ref=out.ref)).body
    assert "a2kay:projection" not in body


def test_non_projecting_kind_attachment_gets_no_status(tmp_path: Path) -> None:
    router, _ = _setup(tmp_path)
    run(
        router.create(
            type_="project",
            id_="136",
            title="a2kay",
            attach=Attach(local_file=_drop(tmp_path, "deck.html", _html_bytes()), role="source"),
        ),
    )
    assert _projection_status(router, "project/136") is None


def test_update_without_new_attachment_does_not_remark_pending(tmp_path: Path) -> None:
    router, _ = _setup(tmp_path)
    _project(router)
    run(
        router.create(
            type_="artifact",
            title="Deck",
            parent="project/136",
            attach=Attach(local_file=_drop(tmp_path, "deck.html", _html_bytes()), role="source"),
        ),
    )
    # Simulate projection having completed: flip status to done.
    run(router.update(ref="artifact/deck", version=_version(router, "artifact/deck"), projection={"status": "done"}))
    assert _projection_status(router, "artifact/deck") == "done"
    # A body-only update (no new source attachment) must NOT re-mark pending.
    run(router.update(ref="artifact/deck", version=_version(router, "artifact/deck"), body="hand-written note\n"))
    assert _projection_status(router, "artifact/deck") == "done"


def test_update_with_new_source_attachment_remarks_pending(tmp_path: Path) -> None:
    router, _ = _setup(tmp_path)
    _project(router)
    run(
        router.create(
            type_="artifact",
            title="Deck",
            parent="project/136",
            attach=Attach(local_file=_drop(tmp_path, "deck.html", _html_bytes()), role="source"),
        ),
    )
    run(router.update(ref="artifact/deck", version=_version(router, "artifact/deck"), projection={"status": "done"}))
    # A replacement source attachment re-marks pending (D3 open-question: yes).
    run(
        router.update(
            ref="artifact/deck",
            version=_version(router, "artifact/deck"),
            attach=Attach(local_file=_drop(tmp_path, "deck-v2.html", b"<html><body>v2</body></html>"), role="source"),
        ),
    )
    assert _projection_status(router, "artifact/deck") == "pending"
