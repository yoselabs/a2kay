from __future__ import annotations

import importlib
from typing import TYPE_CHECKING

import pytest

from a2kay.core.typed_errors import NoAttachmentError
from a2kay.wire.models import Attach
from tests._helpers import latest, run

if TYPE_CHECKING:
    from pathlib import Path

    from a2kay.routers.entity import EntityRouter
    from tests.conftest import Vault


def _drop(tmp_path: Path, name: str, data: bytes) -> str:
    p = tmp_path / "_ingest" / name
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(data)
    return str(p)


def _xlsx_bytes(tmp_path: Path) -> bytes:
    wb = importlib.import_module("openpyxl").Workbook()
    ws = wb.active
    assert ws is not None
    ws.append(["name", "value"])
    ws.append(["alpha", 42])
    p = tmp_path / "_fixture.xlsx"
    wb.save(p)
    return p.read_bytes()


def _project(router: EntityRouter) -> None:
    run(router.create(type_="project", id_="136", title="a2kay", body="Notes.\n"))


def test_create_with_inline_attachment_stores_it(tmp_path: Path, vault: Vault) -> None:
    router, layout = vault.entity_router(), vault.layout
    data = _xlsx_bytes(tmp_path)
    run(
        router.create(
            type_="project",
            id_="136",
            title="a2kay",
            attach=Attach(local_file=_drop(tmp_path, "estimate.xlsx", data)),
            body="Notes.\n",
        ),
    )
    stored = layout.vault_root / "Projects" / "136-a2kay" / "attachments" / "estimate.xlsx"
    assert stored.exists()
    assert stored.read_bytes() == data


def test_attachment_returns_bytes(tmp_path: Path, vault: Vault) -> None:
    router = vault.entity_router()
    data = _xlsx_bytes(tmp_path)
    run(
        router.create(
            type_="project",
            id_="136",
            title="a2kay",
            attach=Attach(local_file=_drop(tmp_path, "estimate.xlsx", data)),
            body="Notes.\n",
        ),
    )
    out = run(router.attachment(ref="project/136", name="estimate.xlsx"))
    assert out.name == "estimate.xlsx"
    assert out.bytes == data


def test_attachment_without_one_errors(vault: Vault) -> None:
    router = vault.entity_router()
    _project(router)
    with pytest.raises(NoAttachmentError):
        run(router.attachment(ref="project/136"))


def _html_bytes() -> bytes:
    return b"<html><body><h1>Deck</h1><p>hello</p></body></html>"


def _status_of(router: EntityRouter, ref: str) -> str | None:
    projection = run(router.read(ref=ref)).meta.attachments[0].projection
    return None if projection is None else projection.status


def _deck(tmp_path: Path, router: EntityRouter) -> str:
    _project(router)
    run(
        router.create(
            type_="doc", title="Deck", parent="project/136", attach=Attach(local_file=_drop(tmp_path, "deck.html", _html_bytes()))
        )
    )
    sha = run(router.read(ref="doc/deck")).meta.attachments[0].sha256
    assert sha is not None
    run(router.write_projection(ref="doc/deck", name="deck.html", sha256=sha, status="done", text="# Deck\n\nhello\n"))
    return sha


def test_the_same_bytes_attached_again_keep_their_projection(tmp_path: Path, vault: Vault) -> None:
    router = vault.entity_router()
    _deck(tmp_path, router)

    run(
        router.update(
            ref="doc/deck", version=latest(router, "doc/deck"), attach=Attach(local_file=_drop(tmp_path, "deck.html", _html_bytes()))
        )
    )

    assert _status_of(router, "doc/deck") == "done"


def test_new_bytes_under_the_same_name_wait_for_a_new_projection(tmp_path: Path, vault: Vault) -> None:
    router = vault.entity_router()
    _deck(tmp_path, router)

    run(
        router.update(
            ref="doc/deck",
            version=latest(router, "doc/deck"),
            attach=Attach(local_file=_drop(tmp_path, "deck.html", b"<html><body>v2</body></html>")),
        ),
    )

    assert _status_of(router, "doc/deck") == "pending"


def test_a_projection_of_bytes_the_entry_no_longer_holds_is_not_recorded(tmp_path: Path, vault: Vault) -> None:
    router = vault.entity_router()
    _project(router)
    run(
        router.create(
            type_="doc", title="Deck", parent="project/136", attach=Attach(local_file=_drop(tmp_path, "deck.html", _html_bytes()))
        )
    )

    out = run(router.write_projection(ref="doc/deck", name="deck.html", sha256="0" * 64, status="done", text="stale\n"))

    assert out.changed is False
    assert _status_of(router, "doc/deck") == "pending"
