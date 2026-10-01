"""Read-enricher seam + the attachments enricher (surface-hardening D).

The pipeline is first-party (package-registered, never vault-supplied), read-only
(no writer is ever handed to an enricher), and field-keyed (an enricher runs only
when at least one of its declared ``fields`` is present on the entity). Outputs are
shallow-merged under a ``meta`` envelope; the pipeline is pure. The first shipped
enricher is ``attachments``, keyed on the ``attachments`` frontmatter field.

Every byte lands under ``tmp_path`` — never the real vault.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from a2kay.core.document import Document
from a2kay.core.entity import Entity
from a2kay.routers.entity import EntityRouter
from a2kay.services.enrichers import (
    ATTACHMENTS_ENRICHER,
    DEFAULT_ENRICHERS,
    PROJECTION_ENRICHER,
    EnrichContext,
    Enricher,
    run_enrichers,
)
from a2kay.services.validation import ValidationService
from tests._helpers import latest, run
from tests.conftest import build_vault

if TYPE_CHECKING:
    from pathlib import Path

    from a2kay.core.layout import VaultLayout
    from a2kay.services.graph_store import GraphStore


def _setup(tmp_path: Path) -> tuple[EntityRouter, VaultLayout, GraphStore]:
    v = build_vault(tmp_path)
    layout, ontology, graph = v.layout, v.ontology, v.graph
    validation = ValidationService(schemas=ontology, ref_resolver=graph)
    router = EntityRouter(vault_root=layout.vault_root, ontology=ontology, validation=validation, graph=graph, instance="kay-test")
    return router, layout, graph


def _drop(tmp_path: Path, name: str, data: bytes) -> str:
    """Stage ``data`` as a real file named ``name``; return its path for ``file_path``.

    Bytes reach the vault only via a path the server reads itself — the inline
    ``file: bytes`` param is gone (attachment-ingestion §1).
    """
    p = tmp_path / "_ingest" / name
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(data)
    return str(p)


# --- field-keying -----------------------------------------------------------


def test_enricher_runs_only_when_field_present(tmp_path: Path) -> None:
    _router, _layout, graph = _setup(tmp_path)
    ran: list[str] = []

    class _Probe:
        fields: tuple[str, ...] = ("attachments",)

        def enrich(self, ctx: EnrichContext) -> dict[str, Any]:
            ran.append("yes")
            return {"probe": True}

    # No attachments field → the probe does not run, contributes nothing.
    doc = Document(frontmatter={"type": "note", "id": "x", "title": "X"}, body="")
    ctx = EnrichContext(entity=Entity.from_document("note", doc, id="x", uri="kay://entity/note/x"), graph=graph)
    assert run_enrichers(ctx, [_Probe()]) == {}
    assert ran == []

    # With the field present → it runs and its output lands under meta.
    doc2 = Document(frontmatter={"type": "note", "id": "y", "attachments": []}, body="")
    ctx2 = EnrichContext(entity=Entity.from_document("note", doc2, id="y", uri="kay://entity/note/y"), graph=graph)
    assert run_enrichers(ctx2, [_Probe()]) == {"probe": True}
    assert ran == ["yes"]


def test_pipeline_hands_no_writer(tmp_path: Path) -> None:
    # Purity by construction: EnrichContext exposes only read views, never a writer.
    _router, _layout, graph = _setup(tmp_path)
    doc = Document(frontmatter={"type": "note", "id": "x"}, body="")
    ctx = EnrichContext(entity=Entity.from_document("note", doc, id="x", uri="kay://entity/note/x"), graph=graph)
    for attr in ("write", "update", "writer", "router", "_vault"):
        assert not hasattr(ctx, attr), f"EnrichContext must not expose {attr}"


def test_attachments_enricher_is_a_valid_enricher() -> None:
    # Structural-protocol conformance (declared fields + enrich).
    assert isinstance(ATTACHMENTS_ENRICHER, Enricher)
    assert ATTACHMENTS_ENRICHER.fields == ("attachments",)


# --- attachments enricher through read --------------------------------------


def test_read_entity_with_attachments_reports_meta(tmp_path: Path) -> None:
    router, _layout, _graph = _setup(tmp_path)
    run(router.create(type_="project", id_="101", slug="call", frontmatter={"title": "Call"}))
    run(router.update(type_="project", id_="101", version=latest(router, "project", "101"), file_path=_drop(tmp_path, "mic.wav", b"MIC")))
    run(
        router.update(type_="project", id_="101", version=latest(router, "project", "101"), file_path=_drop(tmp_path, "system.wav", b"SYS"))
    )
    read = run(router.read(type_="project", id_="101"))
    meta = read.meta["attachments"]
    assert meta["count"] == 2
    assert meta["has_raw"] is True
    assert set(meta["names"]) == {"mic.wav", "system.wav"}


def test_read_entity_without_attachments_has_empty_meta(tmp_path: Path) -> None:
    router, _layout, _graph = _setup(tmp_path)
    run(router.create(type_="note", slug="ideas", frontmatter={"title": "Ideas"}))
    read = run(router.read(type_="note", id_="ideas"))
    assert read.meta == {}


# --- projection-status enricher (attachment-projection D6) -------------------


def test_projection_enricher_is_registered_second() -> None:
    assert isinstance(PROJECTION_ENRICHER, Enricher)
    assert PROJECTION_ENRICHER.fields == ("projection_status",)
    # Registered as the SECOND enricher on the pipeline.
    assert DEFAULT_ENRICHERS[1] is PROJECTION_ENRICHER


def test_projection_enricher_reports_status_engine_fidelity(tmp_path: Path) -> None:
    _router, _layout, graph = _setup(tmp_path)
    doc = Document(
        frontmatter={
            "type": "artifact",
            "id": "d1",
            "projection_status": "done",
            "projection": {"engine": "trafilatura@1", "fidelity": "high"},
        },
        body="",
    )
    ctx = EnrichContext(entity=Entity.from_document("artifact", doc, id="d1", uri="kay://entity/artifact/d1"), graph=graph)
    meta = run_enrichers(ctx, DEFAULT_ENRICHERS)
    assert meta["projection"] == {"status": "done", "engine": "trafilatura@1", "fidelity": "high"}


def test_projection_enricher_status_only_when_no_block(tmp_path: Path) -> None:
    _router, _layout, graph = _setup(tmp_path)
    doc = Document(frontmatter={"type": "artifact", "id": "p1", "projection_status": "pending"}, body="")
    ctx = EnrichContext(entity=Entity.from_document("artifact", doc, id="p1", uri="kay://entity/artifact/p1"), graph=graph)
    meta = run_enrichers(ctx, DEFAULT_ENRICHERS)
    assert meta["projection"] == {"status": "pending"}


def test_non_projecting_entity_carries_no_projection_meta(tmp_path: Path) -> None:
    router, _layout, _graph = _setup(tmp_path)
    run(router.create(type_="note", slug="plain", frontmatter={"title": "Plain"}))
    read = run(router.read(type_="note", id_="plain"))
    assert "projection" not in read.meta
