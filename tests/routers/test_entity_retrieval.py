"""Wire ceiling, resource_link, and fetch_resource (surface-hardening F1).

``download(format="bytes")`` and ``fetch_resource`` route every byte through one
choke point that refuses anything over the 1 MiB wire ceiling with
``attachment_too_large_for_wire``. ``download(format="link")`` returns a durable
``kay://attachment/{type}/{id}/{name}`` resource_link (no bytes). ``fetch_resource``
resolves that uri to bytes, applying the same vault-boundary check BEFORE any read.

Every byte lands under ``tmp_path`` — never the real vault.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from a2kay.core.attachments import WIRE_BYTES_LIMIT
from a2kay.core.typed_errors import AttachmentTooLargeError, ValidationError
from a2kay.routers.entity import EntityRouter
from a2kay.services.validation import ValidationService
from tests._helpers import latest, run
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
    """Stage ``data`` as a real file named ``name``; return its path for ``file_path``.

    Bytes reach the vault only via a path the server reads itself — the inline
    ``file: bytes`` param is gone (attachment-ingestion §1).
    """
    p = tmp_path / "_ingest" / name
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(data)
    return str(p)


# --- format=link → resource_link --------------------------------------------


def test_download_link_returns_resource_link(tmp_path: Path) -> None:
    router, _ = _setup(tmp_path)
    run(router.create(type_="project", id_="101", slug="call", frontmatter={"title": "Call"}))
    run(router.update(type_="project", id_="101", version=latest(router, "project", "101"), file_path=_drop(tmp_path, "mic.wav", b"MIC")))
    out = run(router.download(type_="project", id_="101", name="mic.wav", format_="link"))
    assert out.bytes == b""
    assert out.link is not None
    assert out.link.uri == "kay://attachment/project/101/mic.wav"
    assert out.link.name == "mic.wav"
    assert out.link.size == 3
    assert out.link.media_type is not None


def test_download_link_works_over_ceiling(tmp_path: Path) -> None:
    # A link is a durable handle even when the bytes exceed the wire ceiling.
    router, _ = _setup(tmp_path)
    run(router.create(type_="project", id_="102", slug="big", frontmatter={"title": "Big"}))
    big = b"x" * (WIRE_BYTES_LIMIT + 10)
    run(router.update(type_="project", id_="102", version=latest(router, "project", "102"), file_path=_drop(tmp_path, "huge.wav", big)))
    out = run(router.download(type_="project", id_="102", name="huge.wav", format_="link"))
    assert out.link is not None
    assert out.link.size == WIRE_BYTES_LIMIT + 10
    assert out.bytes == b""


# --- ceiling on format=bytes ------------------------------------------------


def test_download_bytes_over_ceiling_refused(tmp_path: Path) -> None:
    router, _ = _setup(tmp_path)
    run(router.create(type_="project", id_="102", slug="big", frontmatter={"title": "Big"}))
    big = b"x" * (WIRE_BYTES_LIMIT + 10)
    run(router.update(type_="project", id_="102", version=latest(router, "project", "102"), file_path=_drop(tmp_path, "huge.wav", big)))
    with pytest.raises(AttachmentTooLargeError) as exc:
        run(router.download(type_="project", id_="102", name="huge.wav", format_="bytes"))
    d = exc.value.details
    assert d["reason"] == "attachment_too_large_for_wire"
    assert d["size"] == WIRE_BYTES_LIMIT + 10
    assert d["limit"] == WIRE_BYTES_LIMIT
    assert d["uri"] == "kay://attachment/project/102/huge.wav"
    assert "link" in d["hint"]


def test_download_bytes_at_ceiling_ok(tmp_path: Path) -> None:
    router, _ = _setup(tmp_path)
    run(router.create(type_="project", id_="103", slug="ok", frontmatter={"title": "OK"}))
    payload = b"y" * WIRE_BYTES_LIMIT
    run(router.update(type_="project", id_="103", version=latest(router, "project", "103"), file_path=_drop(tmp_path, "edge.wav", payload)))
    out = run(router.download(type_="project", id_="103", name="edge.wav", format_="bytes"))
    assert out.bytes == payload


# --- fetch_resource ---------------------------------------------------------


def test_fetch_resource_returns_bytes(tmp_path: Path) -> None:
    router, _ = _setup(tmp_path)
    run(router.create(type_="project", id_="101", slug="call", frontmatter={"title": "Call"}))
    run(router.update(type_="project", id_="101", version=latest(router, "project", "101"), file_path=_drop(tmp_path, "mic.wav", b"MIC")))
    out = run(router.fetch_resource(uri="kay://attachment/project/101/mic.wav"))
    assert out.bytes == b"MIC"
    assert out.name == "mic.wav"


def test_fetch_resource_over_ceiling_refused(tmp_path: Path) -> None:
    router, _ = _setup(tmp_path)
    run(router.create(type_="project", id_="102", slug="big", frontmatter={"title": "Big"}))
    big = b"x" * (WIRE_BYTES_LIMIT + 10)
    run(router.update(type_="project", id_="102", version=latest(router, "project", "102"), file_path=_drop(tmp_path, "huge.wav", big)))
    with pytest.raises(AttachmentTooLargeError) as exc:
        run(router.fetch_resource(uri="kay://attachment/project/102/huge.wav"))
    assert exc.value.details["reason"] == "attachment_too_large_for_wire"


def test_fetch_resource_escaping_uri_refused(tmp_path: Path) -> None:
    router, layout = _setup(tmp_path)
    run(router.create(type_="project", id_="101", slug="call", frontmatter={"title": "Call"}))
    # A hostile legacy `attachment` ref escaping the vault must be refused BEFORE any read.
    _hand_edit(layout.vault_root, router, "101", "attachment: ../../../../etc/passwd")
    with pytest.raises(ValidationError) as exc:
        run(router.fetch_resource(uri="kay://attachment/project/101/passwd"))
    # Either a bad-name/out-of-bounds refusal — never a leak.
    assert exc.value.details["reason"] in {"attachment_out_of_bounds", "no_attachment"}


def test_fetch_resource_bad_scheme_refused(tmp_path: Path) -> None:
    router, _ = _setup(tmp_path)
    with pytest.raises(ValidationError) as exc:
        run(router.fetch_resource(uri="kay://entity/project/101"))
    assert exc.value.details["reason"] == "invalid_resource_uri"


def _hand_edit(vault: Path, router: EntityRouter, id_: str, line: str) -> None:
    """Add a frontmatter line the way an import or a hand edit would — past the write path."""
    path = vault / run(router.read(type_="project", id_=id_)).path
    path.write_text(path.read_text(encoding="utf-8").replace("---\n", f"---\n{line}\n", 1), encoding="utf-8")
