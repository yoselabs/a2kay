"""Tests for the generic raw-attachment model (entity-attachments, D-1..D-3).

Any entity carries ``0..N`` raw attachments recorded in its ``attachments``
frontmatter list and stored *under the entity's own directory* (container →
``{dir}/attachments/{name}``; leaf → sibling ``{stem}.attachments/{name}``). No
conversion, no stub. ``create``/``update`` take a ``file_path`` the server reads
itself (the inline ``file: bytes`` param is gone — attachment-ingestion §1);
guards fire before the file is opened. ``download`` is node-scoped, named,
boundary-checked, and ``format``-shaped.

Async verbs are driven via ``asyncio.run`` (AGENTS.md §2). Every byte lands under
``tmp_path`` — never the real vault.
"""

from __future__ import annotations

import os
from typing import TYPE_CHECKING

import pytest

from a2kay.core.attachments import WIRE_BYTES_LIMIT
from a2kay.core.typed_errors import NoAttachmentError, ValidationError
from a2kay.core.uri import ref as entity_ref
from a2kay.routers.entity import EntityRouter
from a2kay.services.files.attachments import _MAX_ATTACHMENT_BYTES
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
    """Stage ``data`` as a real file named ``name``; return its path for ``file_path``."""
    p = tmp_path / "_ingest" / name
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(data)
    return str(p)


# --- Group 2: storage + frontmatter model -----------------------------------


def test_container_entity_stores_attachment_under_attachments_dir(tmp_path: Path) -> None:
    router, layout = _setup(tmp_path)
    run(router.create(type_="project", id_="136", slug="a2kay", frontmatter={"title": "a2kay"}))
    run(
        router.update(
            type_="project", id_="136", version=latest(router, "project", "136"), file_path=_drop(tmp_path, "diagram.png", b"PNG-BYTES")
        )
    )
    vault = layout.vault_root
    stored = vault / "Projects" / "136-a2kay" / "attachments" / "diagram.png"
    assert stored.read_bytes() == b"PNG-BYTES"
    doc = _read_fm(router, "project", "136")
    atts = doc["attachments"]
    assert len(atts) == 1
    assert atts[0]["name"] == "diagram.png"
    assert atts[0]["size"] == len(b"PNG-BYTES")
    assert atts[0]["media_type"] == "image/png"
    assert "role" in atts[0]


def test_leaf_entity_stores_attachment_in_sibling_dir(tmp_path: Path) -> None:
    router, layout = _setup(tmp_path)
    run(router.create(type_="note", slug="ideas", frontmatter={"title": "Ideas"}))
    run(
        router.update(type_="note", id_="ideas", version=latest(router, "note", "ideas"), file_path=_drop(tmp_path, "ref.pdf", b"%PDF-1.4"))
    )
    vault = layout.vault_root
    stored = vault / "Notes" / "ideas.attachments" / "ref.pdf"
    assert stored.read_bytes() == b"%PDF-1.4"
    doc = _read_fm(router, "note", "ideas")
    assert doc["attachments"][0]["name"] == "ref.pdf"
    assert doc["attachments"][0]["media_type"] == "application/pdf"


def test_multiple_attachments_accumulate(tmp_path: Path) -> None:
    router, _ = _setup(tmp_path)
    run(router.create(type_="project", id_="101", slug="call", frontmatter={"title": "Call"}))
    run(router.update(type_="project", id_="101", version=latest(router, "project", "101"), file_path=_drop(tmp_path, "mic.wav", b"aaa")))
    run(
        router.update(
            type_="project", id_="101", version=latest(router, "project", "101"), file_path=_drop(tmp_path, "system.wav", b"bbbb")
        )
    )
    atts = _read_fm(router, "project", "101")["attachments"]
    assert [a["name"] for a in atts] == ["mic.wav", "system.wav"]
    assert [a["size"] for a in atts] == [3, 4]


# --- Group 3: attach via create/update + guards -----------------------------


def test_create_with_file_attaches(tmp_path: Path) -> None:
    router, layout = _setup(tmp_path)
    run(router.create(type_="project", id_="200", slug="new", frontmatter={"title": "New"}, file_path=_drop(tmp_path, "a.txt", b"DATA")))
    stored = layout.vault_root / "Projects" / "200-new" / "attachments" / "a.txt"
    assert stored.read_bytes() == b"DATA"
    assert _read_fm(router, "project", "200")["attachments"][0]["name"] == "a.txt"


def test_bad_name_rejected_before_write(tmp_path: Path) -> None:
    """An explicit traversal-bearing `attachment_name` is refused even for a valid path."""
    router, layout = _setup(tmp_path)
    run(router.create(type_="project", id_="136", slug="a2kay", frontmatter={"title": "a2kay"}))
    src = _drop(tmp_path, "harmless.png", b"x")
    with pytest.raises(ValidationError) as exc:
        run(
            router.update(
                type_="project", id_="136", version=latest(router, "project", "136"), file_path=src, attachment_name="../../etc/evil"
            )
        )
    assert exc.value.details["reason"] == "invalid_attachment_name"
    # Nothing written outside the entity dir, and no attachments recorded.
    assert not (layout.vault_root / "etc").exists()
    assert "attachments" not in _read_fm(router, "project", "136")


def test_explicit_attachment_name_overrides_the_basename(tmp_path: Path) -> None:
    router, layout = _setup(tmp_path)
    run(router.create(type_="project", id_="136", slug="a2kay", frontmatter={"title": "a2kay"}))
    src = _drop(tmp_path, "IMG_4821.png", b"PNG")
    run(router.update(type_="project", id_="136", version=latest(router, "project", "136"), file_path=src, attachment_name="floorplan.png"))
    atts = _read_fm(router, "project", "136")["attachments"]
    assert [a["name"] for a in atts] == ["floorplan.png"]
    assert (layout.vault_root / "Projects" / "136-a2kay" / "attachments" / "floorplan.png").read_bytes() == b"PNG"


def test_oversized_file_rejected_on_stat_without_being_read(tmp_path: Path) -> None:
    """The cap decides on `stat()`, so a 1 GiB+ file never enters memory.

    Staged sparse (`truncate`) precisely to prove the point: materializing the
    payload to test the cap would be the very thing the guard exists to avoid.
    """
    router, layout = _setup(tmp_path)
    run(router.create(type_="project", id_="136", slug="a2kay", frontmatter={"title": "a2kay"}))
    big = tmp_path / "_ingest" / "big.wav"
    big.parent.mkdir(parents=True, exist_ok=True)
    with big.open("wb") as fh:
        fh.truncate(_MAX_ATTACHMENT_BYTES + 1)
    assert big.stat().st_size == _MAX_ATTACHMENT_BYTES + 1

    with pytest.raises(ValidationError) as exc:
        run(router.update(type_="project", id_="136", version=latest(router, "project", "136"), file_path=str(big)))
    assert exc.value.details["reason"] == "attachment_too_large"
    assert not (layout.vault_root / "Projects" / "136-a2kay" / "attachments").exists()


def test_non_regular_file_rejected_before_any_read(tmp_path: Path) -> None:
    """A directory or a FIFO is refused `attachment_not_a_file`.

    Reading a FIFO would block the server forever, so `is_file()` must gate the
    open — this is why the guard cannot live after the read (design D3).
    """
    router, _ = _setup(tmp_path)
    run(router.create(type_="project", id_="136", slug="a2kay", frontmatter={"title": "a2kay"}))

    a_dir = tmp_path / "_ingest" / "a_directory"
    a_dir.mkdir(parents=True, exist_ok=True)
    with pytest.raises(ValidationError) as exc:
        run(router.update(type_="project", id_="136", version=latest(router, "project", "136"), file_path=str(a_dir)))
    assert exc.value.details["reason"] == "attachment_not_a_file"

    fifo = tmp_path / "_ingest" / "a_fifo"
    os.mkfifo(fifo)
    with pytest.raises(ValidationError) as exc:
        run(router.update(type_="project", id_="136", version=latest(router, "project", "136"), file_path=str(fifo)))
    assert exc.value.details["reason"] == "attachment_not_a_file"

    missing = tmp_path / "_ingest" / "nope.png"
    with pytest.raises(ValidationError) as exc:
        run(router.update(type_="project", id_="136", version=latest(router, "project", "136"), file_path=str(missing)))
    assert exc.value.details["reason"] == "attachment_not_a_file"


def test_disallowed_type_rejected(tmp_path: Path) -> None:
    router, layout = _setup(tmp_path)
    run(router.create(type_="project", id_="136", slug="a2kay", frontmatter={"title": "a2kay"}))
    with pytest.raises(ValidationError) as exc:
        run(
            router.update(
                type_="project", id_="136", version=latest(router, "project", "136"), file_path=_drop(tmp_path, "evil.sh", b"#!/bin/sh")
            )
        )
    assert exc.value.details["reason"] == "attachment_type_not_allowed"
    assert not (layout.vault_root / "Projects" / "136-a2kay" / "attachments").exists()


# --- Group 4: node-scoped, boundary-checked download ------------------------


def test_download_named_attachment(tmp_path: Path) -> None:
    router, _ = _setup(tmp_path)
    run(router.create(type_="project", id_="101", slug="call", frontmatter={"title": "Call"}))
    run(router.update(type_="project", id_="101", version=latest(router, "project", "101"), file_path=_drop(tmp_path, "mic.wav", b"MIC")))
    run(
        router.update(type_="project", id_="101", version=latest(router, "project", "101"), file_path=_drop(tmp_path, "system.wav", b"SYS"))
    )
    out = run(router.download(type_="project", id_="101", name="mic.wav"))
    assert out.bytes == b"MIC"
    assert out.name == "mic.wav"
    assert out.filename == "mic.wav"


def test_download_sole_attachment_without_name(tmp_path: Path) -> None:
    router, _ = _setup(tmp_path)
    run(router.create(type_="project", id_="136", slug="a2kay", frontmatter={"title": "a2kay"}))
    run(router.update(type_="project", id_="136", version=latest(router, "project", "136"), file_path=_drop(tmp_path, "only.png", b"ONE")))
    out = run(router.download(type_="project", id_="136"))
    assert out.bytes == b"ONE"


def test_download_ambiguous_without_name_fails(tmp_path: Path) -> None:
    router, _ = _setup(tmp_path)
    run(router.create(type_="project", id_="101", slug="call", frontmatter={"title": "Call"}))
    run(router.update(type_="project", id_="101", version=latest(router, "project", "101"), file_path=_drop(tmp_path, "mic.wav", b"MIC")))
    run(
        router.update(type_="project", id_="101", version=latest(router, "project", "101"), file_path=_drop(tmp_path, "system.wav", b"SYS"))
    )
    with pytest.raises(ValidationError) as exc:
        run(router.download(type_="project", id_="101"))
    assert exc.value.details["reason"] == "ambiguous_attachment"


def test_download_no_attachment_fails(tmp_path: Path) -> None:
    router, _ = _setup(tmp_path)
    run(router.create(type_="project", id_="136", slug="a2kay", frontmatter={"title": "a2kay"}))
    with pytest.raises(NoAttachmentError):
        run(router.download(type_="project", id_="136"))


def test_download_out_of_bounds_reference_refused(tmp_path: Path) -> None:
    router, layout = _setup(tmp_path)
    run(router.create(type_="project", id_="136", slug="a2kay", frontmatter={"title": "a2kay"}))
    # Craft a hostile legacy `attachment` frontmatter reference (imported/out-of-band).
    _hand_edit(layout.vault_root, router, "136", "attachment: ../../../../etc/passwd")
    with pytest.raises(ValidationError) as exc:
        run(router.download(type_="project", id_="136"))
    assert exc.value.details["reason"] == "attachment_out_of_bounds"


def test_download_format_link_returns_resource_link(tmp_path: Path) -> None:
    router, _ = _setup(tmp_path)
    run(router.create(type_="project", id_="136", slug="a2kay", frontmatter={"title": "a2kay"}))
    run(router.update(type_="project", id_="136", version=latest(router, "project", "136"), file_path=_drop(tmp_path, "only.png", b"ONE")))
    out = run(router.download(type_="project", id_="136", name="only.png", format_="link"))
    assert out.link is not None
    assert out.link.uri == "kay://attachment/project/136/only.png"
    assert out.bytes == b""


# --- Group 5: attach upserts by name (attachment-ingestion §7) --------------
#
# `EntityStore.attach` is the byte sink every ingress feeds; these drive it directly
# rather than through a verb, because the upsert is the store's own contract and must
# hold no matter which ingress (file_path, adopt-sweep) called it.


def _attach(router: EntityRouter, type_: str, id_: str, *, data: bytes, name: str, role: str) -> None:
    router._store.attach(entity_ref(type_, id_), data=data, name=name, media_type=None, role=role)


def test_attaching_the_same_name_twice_upserts(tmp_path: Path) -> None:
    """A second attach under one name replaces the entry instead of appending.

    Appending poisoned the entity: `_select_attachment` then saw two candidates and
    every name-less `download` failed `ambiguous_attachment` (attachment-ingestion §7).
    """
    router, layout = _setup(tmp_path)
    run(router.create(type_="project", id_="136", slug="a2kay", frontmatter={"title": "a2kay"}))

    _attach(router, "project", "136", data=b"V1", name="report.pdf", role="supporting")
    _attach(router, "project", "136", data=b"VERSION-2", name="report.pdf", role="source")

    atts = _read_fm(router, "project", "136")["attachments"]
    assert len(atts) == 1, f"expected one entry after upsert, got {[a['name'] for a in atts]}"
    assert atts[0]["name"] == "report.pdf"
    assert atts[0]["size"] == len(b"VERSION-2")
    assert atts[0]["media_type"] == "application/pdf"
    assert atts[0]["role"] == "source"

    # The bytes on disk are the second version, at the same path.
    stored = layout.vault_root / "Projects" / "136-a2kay" / "attachments" / "report.pdf"
    assert stored.read_bytes() == b"VERSION-2"

    # And the entity is not poisoned: a name-less download still resolves.
    assert run(router.download(type_="project", id_="136")).bytes == b"VERSION-2"


def test_repeated_ingestion_of_one_file_is_idempotent(tmp_path: Path) -> None:
    """Three identical attaches leave one entry and byte-identical content.

    The adopt-sweep re-sees every file on every tick, so idempotent re-ingest is a
    precondition for it (design D4/D6).
    """
    router, layout = _setup(tmp_path)
    run(router.create(type_="project", id_="136", slug="a2kay", frontmatter={"title": "a2kay"}))
    for _ in range(3):
        _attach(router, "project", "136", data=b"SAME", name="scan.png", role="supporting")

    atts = _read_fm(router, "project", "136")["attachments"]
    assert len(atts) == 1
    assert atts[0]["size"] == len(b"SAME")
    stored = layout.vault_root / "Projects" / "136-a2kay" / "attachments" / "scan.png"
    assert stored.read_bytes() == b"SAME"


def test_upsert_preserves_the_order_of_other_attachments(tmp_path: Path) -> None:
    router, _ = _setup(tmp_path)
    run(router.create(type_="project", id_="101", slug="call", frontmatter={"title": "Call"}))
    _attach(router, "project", "101", data=b"A", name="mic.wav", role="supporting")
    _attach(router, "project", "101", data=b"BB", name="system.wav", role="supporting")
    _attach(router, "project", "101", data=b"CCC", name="mic.wav", role="supporting")

    atts = _read_fm(router, "project", "101")["attachments"]
    assert [a["name"] for a in atts] == ["mic.wav", "system.wav"], "upsert must not reorder"
    assert [a["size"] for a in atts] == [3, 2]


def test_store_cap_and_wire_ceiling_stay_distinct() -> None:
    """The on-disk store cap governs what may land; the wire ceiling what may stream.

    The cap rose to 1 GiB so the vault's real sidecars (155 MB recordings, genome
    VCFs) are not refused at ingest (design D10). The 1 MiB wire ceiling is
    deliberately untouched: an oversized attachment still refuses to cross the MCP
    wire and returns a resource_link instead.
    """
    assert _MAX_ATTACHMENT_BYTES == 1024 * 1024 * 1024
    assert WIRE_BYTES_LIMIT == 1 * 1024 * 1024
    assert _MAX_ATTACHMENT_BYTES > WIRE_BYTES_LIMIT


def _read_fm(router: EntityRouter, type_: str, id_: str) -> dict:
    read = run(router.read(type_=type_, id_=id_))
    return read.frontmatter


def _hand_edit(vault: Path, router: EntityRouter, id_: str, line: str) -> None:
    """Add a frontmatter line the way an import or a hand edit would — past the write path."""
    path = vault / run(router.read(type_="project", id_=id_)).path
    path.write_text(path.read_text(encoding="utf-8").replace("---\n", f"---\n{line}\n", 1), encoding="utf-8")
