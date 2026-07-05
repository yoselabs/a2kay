"""Tests for the generic raw-attachment model (entity-attachments, D-1..D-3).

Any entity carries ``0..N`` raw attachments recorded in its ``attachments``
frontmatter list and stored *under the entity's own directory* (container →
``{dir}/attachments/{name}``; leaf → sibling ``{stem}.attachments/{name}``). No
conversion, no stub. ``create``/``update`` take inline ``file`` bytes +
``attachment_name``; guards fire before writing. ``download`` is node-scoped,
named, boundary-checked, and ``format``-shaped.

Async verbs are driven via ``asyncio.run`` (AGENTS.md §2). Every byte lands under
``tmp_path`` — never the real vault.
"""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest

from a2kay.bootstrap.install import install_bootstrap
from a2kay.core.layout import VaultLayout
from a2kay.core.typed_errors import NoAttachmentError, ValidationError
from a2kay.routers._entity_attachments import _MAX_ATTACHMENT_BYTES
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


# --- Group 2: storage + frontmatter model -----------------------------------


def test_container_entity_stores_attachment_under_attachments_dir(tmp_path: Path) -> None:
    router, layout = _setup(tmp_path)
    _run(router.create(entity_type="project", id="136", slug="a2kay", frontmatter={"title": "a2kay"}))
    _run(router.update(entity_type="project", id="136", file=b"PNG-BYTES", attachment_name="diagram.png"))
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
    _run(router.create(entity_type="note", slug="ideas", frontmatter={"title": "Ideas"}))
    _run(router.update(entity_type="note", id="ideas", file=b"%PDF-1.4", attachment_name="ref.pdf"))
    vault = layout.vault_root
    stored = vault / "Notes" / "ideas.attachments" / "ref.pdf"
    assert stored.read_bytes() == b"%PDF-1.4"
    doc = _read_fm(router, "note", "ideas")
    assert doc["attachments"][0]["name"] == "ref.pdf"
    assert doc["attachments"][0]["media_type"] == "application/pdf"


def test_multiple_attachments_accumulate(tmp_path: Path) -> None:
    router, _ = _setup(tmp_path)
    _run(router.create(entity_type="project", id="c1", slug="call", frontmatter={"title": "Call"}))
    _run(router.update(entity_type="project", id="c1", file=b"aaa", attachment_name="mic.wav"))
    _run(router.update(entity_type="project", id="c1", file=b"bbbb", attachment_name="system.wav"))
    atts = _read_fm(router, "project", "c1")["attachments"]
    assert [a["name"] for a in atts] == ["mic.wav", "system.wav"]
    assert [a["size"] for a in atts] == [3, 4]


# --- Group 3: attach via create/update + guards -----------------------------


def test_create_with_file_attaches(tmp_path: Path) -> None:
    router, layout = _setup(tmp_path)
    _run(router.create(entity_type="project", id="200", slug="new", frontmatter={"title": "New"}, file=b"DATA", attachment_name="a.txt"))
    stored = layout.vault_root / "Projects" / "200-new" / "attachments" / "a.txt"
    assert stored.read_bytes() == b"DATA"
    assert _read_fm(router, "project", "200")["attachments"][0]["name"] == "a.txt"


def test_bad_name_rejected_before_write(tmp_path: Path) -> None:
    router, layout = _setup(tmp_path)
    _run(router.create(entity_type="project", id="136", slug="a2kay", frontmatter={"title": "a2kay"}))
    with pytest.raises(ValidationError) as exc:
        _run(router.update(entity_type="project", id="136", file=b"x", attachment_name="../../etc/evil"))
    assert exc.value.details["reason"] == "invalid_attachment_name"
    # Nothing written outside the entity dir, and no attachments recorded.
    assert not (layout.vault_root / "etc").exists()
    assert "attachments" not in _read_fm(router, "project", "136")


def test_oversized_payload_rejected(tmp_path: Path) -> None:
    router, layout = _setup(tmp_path)
    _run(router.create(entity_type="project", id="136", slug="a2kay", frontmatter={"title": "a2kay"}))
    too_big = b"x" * (_MAX_ATTACHMENT_BYTES + 1)
    with pytest.raises(ValidationError) as exc:
        _run(router.update(entity_type="project", id="136", file=too_big, attachment_name="big.bin"))
    assert exc.value.details["reason"] == "attachment_too_large"
    assert not (layout.vault_root / "Projects" / "136-a2kay" / "attachments").exists()


def test_disallowed_type_rejected(tmp_path: Path) -> None:
    router, layout = _setup(tmp_path)
    _run(router.create(entity_type="project", id="136", slug="a2kay", frontmatter={"title": "a2kay"}))
    with pytest.raises(ValidationError) as exc:
        _run(router.update(entity_type="project", id="136", file=b"#!/bin/sh", attachment_name="evil.sh"))
    assert exc.value.details["reason"] == "attachment_type_not_allowed"
    assert not (layout.vault_root / "Projects" / "136-a2kay" / "attachments").exists()


# --- Group 4: node-scoped, boundary-checked download ------------------------


def test_download_named_attachment(tmp_path: Path) -> None:
    router, _ = _setup(tmp_path)
    _run(router.create(entity_type="project", id="c1", slug="call", frontmatter={"title": "Call"}))
    _run(router.update(entity_type="project", id="c1", file=b"MIC", attachment_name="mic.wav"))
    _run(router.update(entity_type="project", id="c1", file=b"SYS", attachment_name="system.wav"))
    out = _run(router.download(entity_type="project", id="c1", name="mic.wav"))
    assert out.bytes == b"MIC"
    assert out.name == "mic.wav"
    assert out.filename == "mic.wav"


def test_download_sole_attachment_without_name(tmp_path: Path) -> None:
    router, _ = _setup(tmp_path)
    _run(router.create(entity_type="project", id="136", slug="a2kay", frontmatter={"title": "a2kay"}))
    _run(router.update(entity_type="project", id="136", file=b"ONE", attachment_name="only.png"))
    out = _run(router.download(entity_type="project", id="136"))
    assert out.bytes == b"ONE"


def test_download_ambiguous_without_name_fails(tmp_path: Path) -> None:
    router, _ = _setup(tmp_path)
    _run(router.create(entity_type="project", id="c1", slug="call", frontmatter={"title": "Call"}))
    _run(router.update(entity_type="project", id="c1", file=b"MIC", attachment_name="mic.wav"))
    _run(router.update(entity_type="project", id="c1", file=b"SYS", attachment_name="system.wav"))
    with pytest.raises(ValidationError) as exc:
        _run(router.download(entity_type="project", id="c1"))
    assert exc.value.details["reason"] == "ambiguous_attachment"


def test_download_no_attachment_fails(tmp_path: Path) -> None:
    router, _ = _setup(tmp_path)
    _run(router.create(entity_type="project", id="136", slug="a2kay", frontmatter={"title": "a2kay"}))
    with pytest.raises(NoAttachmentError):
        _run(router.download(entity_type="project", id="136"))


def test_download_out_of_bounds_reference_refused(tmp_path: Path) -> None:
    router, _layout = _setup(tmp_path)
    _run(router.create(entity_type="project", id="136", slug="a2kay", frontmatter={"title": "a2kay"}))
    # Craft a hostile legacy `attachment` frontmatter reference (imported/out-of-band).
    _run(router.update(entity_type="project", id="136", frontmatter={"attachment": "../../../../etc/passwd"}))
    with pytest.raises(ValidationError) as exc:
        _run(router.download(entity_type="project", id="136"))
    assert exc.value.details["reason"] == "attachment_out_of_bounds"


def test_download_format_link_not_implemented(tmp_path: Path) -> None:
    router, _ = _setup(tmp_path)
    _run(router.create(entity_type="project", id="136", slug="a2kay", frontmatter={"title": "a2kay"}))
    _run(router.update(entity_type="project", id="136", file=b"ONE", attachment_name="only.png"))
    out = _run(router.download(entity_type="project", id="136", name="only.png", format="link"))
    assert out.not_implemented is True
    assert out.bytes == b""


def _read_fm(router: EntityRouter, entity_type: str, id: str) -> dict:
    read = _run(router.read(entity_type=entity_type, id=id))
    return read.frontmatter
