from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from a2kay.core.typed_errors import A2KayError, AttachmentTooLargeError
from a2kay.core.vault.attachments import WIRE_BYTES_LIMIT
from a2kay.wire.models import Attach
from tests._helpers import run

if TYPE_CHECKING:
    from pathlib import Path

    from a2kay.routers.entity import EntityRouter
    from tests.conftest import Vault


def _drop(tmp_path: Path, name: str, data: bytes) -> str:
    p = tmp_path / "_ingest" / name
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(data)
    return str(p)


def _attach(router: EntityRouter, ref: str, local_file: str) -> None:
    version = run(router.read(ref=ref)).meta.version
    run(router.update(ref=ref, version=version, attach=Attach(local_file=local_file)))


def test_attachment_link_names_it_by_ref_and_name(tmp_path: Path, vault: Vault) -> None:
    router = vault.entity_router()
    run(router.create(type_="project", id_="101", title="Call", body="Notes.\n"))
    _attach(router, "project/101", _drop(tmp_path, "mic.wav", b"MIC"))
    out = run(router.attachment(ref="project/101", name="mic.wav", format_="link"))
    assert out.bytes is None
    assert (out.ref, out.name, out.size) == ("project/101", "mic.wav", 3)
    assert out.media_type is not None
    assert "kay://" not in out.model_dump_json()


def test_attachment_link_works_over_ceiling(tmp_path: Path, vault: Vault) -> None:
    router = vault.entity_router()
    run(router.create(type_="project", id_="102", title="Big", body="Notes.\n"))
    big = b"x" * (WIRE_BYTES_LIMIT + 10)
    _attach(router, "project/102", _drop(tmp_path, "huge.wav", big))
    out = run(router.attachment(ref="project/102", name="huge.wav", format_="link"))
    assert out.size == WIRE_BYTES_LIMIT + 10
    assert out.bytes is None


def test_attachment_bytes_over_ceiling_refused(tmp_path: Path, vault: Vault) -> None:
    router = vault.entity_router()
    run(router.create(type_="project", id_="102", title="Big", body="Notes.\n"))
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


def test_attachment_bytes_at_ceiling_ok(tmp_path: Path, vault: Vault) -> None:
    router = vault.entity_router()
    run(router.create(type_="project", id_="103", title="OK", body="Notes.\n"))
    payload = b"y" * WIRE_BYTES_LIMIT
    _attach(router, "project/103", _drop(tmp_path, "edge.wav", payload))
    out = run(router.attachment(ref="project/103", name="edge.wav", format_="bytes"))
    assert out.bytes == payload


def test_attachment_bound_by_the_store_cap_reads_over_the_wire_ceiling(tmp_path: Path, vault: Vault) -> None:
    router = vault.entity_router()
    run(router.create(type_="project", id_="102", title="Big", body="Notes.\n"))
    big = b"x" * (WIRE_BYTES_LIMIT + 10)
    _attach(router, "project/102", _drop(tmp_path, "huge.wav", big))
    out = run(router.attachment(ref="project/102", name="huge.wav", bound="store"))
    assert out.bytes == big


def test_attachment_returns_bytes_and_name(tmp_path: Path, vault: Vault) -> None:
    router = vault.entity_router()
    run(router.create(type_="project", id_="101", title="Call", body="Notes.\n"))
    _attach(router, "project/101", _drop(tmp_path, "mic.wav", b"MIC"))
    out = run(router.attachment(ref="project/101", name="mic.wav"))
    assert out.bytes == b"MIC"
    assert out.name == "mic.wav"


def test_attachment_escaping_reference_refused(vault: Vault) -> None:
    router, layout = vault.entity_router(), vault.layout
    run(router.create(type_="project", id_="101", title="Call", body="Notes.\n"))
    _hand_edit(layout.vault_root / "Projects" / "101-call" / "README.md", "attachments: [{name: ../../../../etc/passwd}]")
    with pytest.raises(A2KayError) as exc:
        run(router.attachment(ref="project/101", name="../../../../etc/passwd"))
    assert exc.value.code in {"invalid_argument", "no_attachment"}


def test_attachment_unknown_format_refused(vault: Vault) -> None:
    router = vault.entity_router()
    run(router.create(type_="project", id_="101", title="Call", body="Notes.\n"))
    with pytest.raises(A2KayError) as exc:
        run(router.attachment(ref="project/101", format_="uri"))
    assert exc.value.code == "invalid_argument"
    assert exc.value.details["allowed"] == ["bytes", "link", "text"]


def _hand_edit(path: Path, line: str) -> None:
    path.write_text(path.read_text(encoding="utf-8").replace("---\n", f"---\n{line}\n", 1), encoding="utf-8")
