"""Read-enricher seam + the attachments enricher (surface-hardening D).

The pipeline is first-party (package-registered, never vault-supplied), read-only
(no writer is ever handed to an enricher), and field-keyed (an enricher runs only
when at least one of its declared ``fields`` is present on the entity). Outputs are
shallow-merged under a ``meta`` envelope; the pipeline is pure. The first shipped
enricher is ``attachments``, keyed on the ``attachments`` frontmatter field.

Every byte lands under ``tmp_path`` — never the real vault.
"""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING

from a2kay.bootstrap.install import install_bootstrap
from a2kay.core.frontmatter_io import Document
from a2kay.core.layout import VaultLayout
from a2kay.routers.entity import EntityRouter
from a2kay.services.enrichers import (
    ATTACHMENTS_ENRICHER,
    DEFAULT_ENRICHERS,
    PROJECTION_ENRICHER,
    EnrichContext,
    Enricher,
    run_enrichers,
)
from a2kay.services.graph_store import GraphStore
from a2kay.services.ontology_store import OntologyStore
from a2kay.services.validation import ValidationService

if TYPE_CHECKING:
    from pathlib import Path


def _setup(tmp_path: Path) -> tuple[EntityRouter, VaultLayout, GraphStore]:
    layout = VaultLayout.resolve("kay-test", tmp_path / "vault", tmp_path / "config")
    layout.scaffold_config()
    layout.ensure_derived()
    install_bootstrap(layout, pack="k")
    ontology = OntologyStore(dir_=layout.ontology_dir, vault=layout.vault_root)
    ontology.load()
    graph = GraphStore.open(layout.graph_db)
    validation = ValidationService(schemas=ontology.schemas, ref_resolver=graph)
    router = EntityRouter(vault_root=layout.vault_root, ontology=ontology, validation=validation, graph=graph, instance="kay-test")
    return router, layout, graph


def _run(coro):
    return asyncio.run(coro)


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
        fields = ("attachments",)

        def enrich(self, ctx: EnrichContext) -> dict:
            ran.append("yes")
            return {"probe": True}

    # No attachments field → the probe does not run, contributes nothing.
    doc = Document(frontmatter={"type": "note", "id": "x", "title": "X"}, body="")
    ctx = EnrichContext(type_="note", id_="x", doc=doc, graph=graph, uri="kay://entity/note/x")
    assert run_enrichers(ctx, [_Probe()]) == {}
    assert ran == []

    # With the field present → it runs and its output lands under meta.
    doc2 = Document(frontmatter={"type": "note", "id": "y", "attachments": []}, body="")
    ctx2 = EnrichContext(type_="note", id_="y", doc=doc2, graph=graph, uri="kay://entity/note/y")
    assert run_enrichers(ctx2, [_Probe()]) == {"probe": True}
    assert ran == ["yes"]


def test_pipeline_hands_no_writer(tmp_path: Path) -> None:
    # Purity by construction: EnrichContext exposes only read views, never a writer.
    _router, _layout, graph = _setup(tmp_path)
    doc = Document(frontmatter={"type": "note", "id": "x"}, body="")
    ctx = EnrichContext(type_="note", id_="x", doc=doc, graph=graph, uri="kay://entity/note/x")
    for attr in ("write", "update", "writer", "router", "_vault"):
        assert not hasattr(ctx, attr), f"EnrichContext must not expose {attr}"


def test_attachments_enricher_is_a_valid_enricher() -> None:
    # Structural-protocol conformance (declared fields + enrich).
    assert isinstance(ATTACHMENTS_ENRICHER, Enricher)
    assert ATTACHMENTS_ENRICHER.fields == ("attachments",)


# --- attachments enricher through read --------------------------------------


def test_read_entity_with_attachments_reports_meta(tmp_path: Path) -> None:
    router, _layout, _graph = _setup(tmp_path)
    _run(router.create(type_="project", id_="c1", slug="call", frontmatter={"title": "Call"}))
    _run(router.update(type_="project", id_="c1", file_path=_drop(tmp_path, "mic.wav", b"MIC")))
    _run(router.update(type_="project", id_="c1", file_path=_drop(tmp_path, "system.wav", b"SYS")))
    read = _run(router.read(type_="project", id_="c1"))
    meta = read.meta["attachments"]
    assert meta["count"] == 2
    assert meta["has_raw"] is True
    assert set(meta["names"]) == {"mic.wav", "system.wav"}


def test_read_entity_without_attachments_has_empty_meta(tmp_path: Path) -> None:
    router, _layout, _graph = _setup(tmp_path)
    _run(router.create(type_="note", slug="ideas", frontmatter={"title": "Ideas"}))
    read = _run(router.read(type_="note", id_="ideas"))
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
    ctx = EnrichContext(type_="artifact", id_="d1", doc=doc, graph=graph, uri="kay://entity/artifact/d1")
    meta = run_enrichers(ctx, DEFAULT_ENRICHERS)
    assert meta["projection"] == {"status": "done", "engine": "trafilatura@1", "fidelity": "high"}


def test_projection_enricher_status_only_when_no_block(tmp_path: Path) -> None:
    _router, _layout, graph = _setup(tmp_path)
    doc = Document(frontmatter={"type": "artifact", "id": "p1", "projection_status": "pending"}, body="")
    ctx = EnrichContext(type_="artifact", id_="p1", doc=doc, graph=graph, uri="kay://entity/artifact/p1")
    meta = run_enrichers(ctx, DEFAULT_ENRICHERS)
    assert meta["projection"] == {"status": "pending"}


def test_non_projecting_entity_carries_no_projection_meta(tmp_path: Path) -> None:
    router, _layout, _graph = _setup(tmp_path)
    _run(router.create(type_="note", slug="plain", frontmatter={"title": "Plain"}))
    read = _run(router.read(type_="note", id_="plain"))
    assert "projection" not in read.meta
