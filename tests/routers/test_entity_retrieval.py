"""Wire ceiling and the attachment link (surface-hardening F1; mcp-wire-v2 resource-retrieval).

``attachment(format="bytes")`` routes every byte through one choke point that refuses
anything over the 1 MiB wire ceiling with ``attachment_too_large``.
``attachment(format="link")`` returns the attachment's ``ref``, ``name``, type and size —
the durable handle — and no bytes. The resolved location is boundary-checked BEFORE any
read. ``download`` and ``fetch_resource`` are merged into ``attachment``.

Every byte lands under ``tmp_path`` — never the real vault.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from a2kay.core.attachments import WIRE_BYTES_LIMIT
from a2kay.core.typed_errors import A2KayError, AttachmentTooLargeError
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
    """Stage ``data`` as a real file named ``name``; return its path for ``attach.local_file``.

    Bytes reach the vault only via a path the server reads itself — the inline
    ``file: bytes`` param is gone (attachment-ingestion §1).
    """
    p = tmp_path / "_ingest" / name
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(data)
    return str(p)


def _attach(router: EntityRouter, ref: str, local_file: str) -> None:
    version = run(router.read(ref=ref)).meta.version
    run(router.update(ref=ref, version=version, attach=Attach(local_file=local_file)))


# --- format=link → the attachment link ---------------------------------------


def test_attachment_link_names_it_by_ref_and_name(tmp_path: Path) -> None:
    router, _ = _setup(tmp_path)
    run(router.create(type_="project", id_="101", title="Call"))
    _attach(router, "project/101", _drop(tmp_path, "mic.wav", b"MIC"))
    out = run(router.attachment(ref="project/101", name="mic.wav", format_="link"))
    assert out.bytes is None
    assert (out.ref, out.name, out.size) == ("project/101", "mic.wav", 3)
    assert out.media_type is not None
    assert "kay://" not in out.model_dump_json()


def test_attachment_link_works_over_ceiling(tmp_path: Path) -> None:
    # A link is a durable handle even when the bytes exceed the wire ceiling.
    router, _ = _setup(tmp_path)
    run(router.create(type_="project", id_="102", title="Big"))
    big = b"x" * (WIRE_BYTES_LIMIT + 10)
    _attach(router, "project/102", _drop(tmp_path, "huge.wav", big))
    out = run(router.attachment(ref="project/102", name="huge.wav", format_="link"))
    assert out.size == WIRE_BYTES_LIMIT + 10
    assert out.bytes is None


# --- ceiling on format=bytes ------------------------------------------------


def test_attachment_bytes_over_ceiling_refused(tmp_path: Path) -> None:
    router, _ = _setup(tmp_path)
    run(router.create(type_="project", id_="102", title="Big"))
    big = b"x" * (WIRE_BYTES_LIMIT + 10)
    _attach(router, "project/102", _drop(tmp_path, "huge.wav", big))
    with pytest.raises(AttachmentTooLargeError) as exc:
        run(router.attachment(ref="project/102", name="huge.wav", format_="bytes"))
    d = exc.value.details
    assert exc.value.code == "attachment_too_large"
    assert d == {
        "size": WIRE_BYTES_LIMIT + 10,
        "limit": WIRE_BYTES_LIMIT,
        "boundary": "wire",
        "ref": "project/102",
        "name": "huge.wav",
    }
    assert exc.value.hint is not None
    assert "link" in exc.value.hint


def test_attachment_bytes_at_ceiling_ok(tmp_path: Path) -> None:
    router, _ = _setup(tmp_path)
    run(router.create(type_="project", id_="103", title="OK"))
    payload = b"y" * WIRE_BYTES_LIMIT
    _attach(router, "project/103", _drop(tmp_path, "edge.wav", payload))
    out = run(router.attachment(ref="project/103", name="edge.wav", format_="bytes"))
    assert out.bytes == payload


def test_attachment_bound_by_the_store_cap_reads_over_the_wire_ceiling(tmp_path: Path) -> None:
    # The internal job spoke is not the agent wire: it is bounded by the store cap.
    router, _ = _setup(tmp_path)
    run(router.create(type_="project", id_="102", title="Big"))
    big = b"x" * (WIRE_BYTES_LIMIT + 10)
    _attach(router, "project/102", _drop(tmp_path, "huge.wav", big))
    out = run(router.attachment(ref="project/102", name="huge.wav", bound="store"))
    assert out.bytes == big


# --- the old fetch_resource cases, on `attachment` ----------------------------


def test_attachment_returns_bytes_and_name(tmp_path: Path) -> None:
    router, _ = _setup(tmp_path)
    run(router.create(type_="project", id_="101", title="Call"))
    _attach(router, "project/101", _drop(tmp_path, "mic.wav", b"MIC"))
    out = run(router.attachment(ref="project/101", name="mic.wav"))
    assert out.bytes == b"MIC"
    assert out.name == "mic.wav"


def test_attachment_escaping_reference_refused(tmp_path: Path) -> None:
    router, layout = _setup(tmp_path)
    run(router.create(type_="project", id_="101", title="Call"))
    # A hand-edited attachment name escaping the vault must be refused BEFORE any read.
    _hand_edit(layout.vault_root / "Projects" / "101-call" / "README.md", "attachments: [{name: ../../../../etc/passwd}]")
    with pytest.raises(A2KayError) as exc:
        run(router.attachment(ref="project/101", name="../../../../etc/passwd"))
    # Either a bad-name/out-of-bounds refusal — never a leak.
    assert exc.value.code in {"invalid_argument", "no_attachment"}


def test_attachment_unknown_format_refused(tmp_path: Path) -> None:
    router, _ = _setup(tmp_path)
    run(router.create(type_="project", id_="101", title="Call"))
    with pytest.raises(A2KayError) as exc:
        run(router.attachment(ref="project/101", format_="uri"))
    assert exc.value.code == "invalid_argument"
    assert exc.value.details["allowed"] == ["bytes", "link", "text"]


def _hand_edit(path: Path, line: str) -> None:
    """Add a frontmatter line the way an import or a hand edit would — past the write path."""
    path.write_text(path.read_text(encoding="utf-8").replace("---\n", f"---\n{line}\n", 1), encoding="utf-8")
