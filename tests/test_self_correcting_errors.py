"""Self-correcting errors (surface-hardening F4).

Every wrong-input typed error carries its valid set in ``details`` so an agent
corrects without a second exploratory round-trip: an unknown type lists the
registered types (``UnknownTypeError``), an unknown query filter field lists the
allowed fields, an unknown download format lists the allowed formats. The five
"type not registered" sites converge onto one ``require_type`` helper; entity-not-
found stays ``NotFoundError``.

Every byte lands under ``tmp_path`` — never the real vault.
"""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING

import pytest

from a2kay.bootstrap.install import install_bootstrap
from a2kay.core.layout import VaultLayout
from a2kay.core.typed_errors import NotFoundError, UnknownTypeError, ValidationError
from a2kay.routers.entity import EntityRouter
from a2kay.services.graph_store import GraphStore
from a2kay.services.ontology_store import OntologyStore, require_type
from a2kay.services.validation import ValidationService

if TYPE_CHECKING:
    from pathlib import Path


def _setup(tmp_path: Path) -> tuple[EntityRouter, OntologyStore]:
    layout = VaultLayout.resolve("kay-test", tmp_path / "vault", tmp_path / "config")
    layout.scaffold_config()
    layout.ensure_derived()
    install_bootstrap(layout, pack="k")
    ontology = OntologyStore(dir_=layout.ontology_dir, vault=layout.vault_root)
    ontology.load()
    graph = GraphStore.open(layout.graph_db)
    validation = ValidationService(schemas=ontology.schemas, ref_resolver=graph)
    router = EntityRouter(vault_root=layout.vault_root, ontology=ontology, validation=validation, graph=graph, instance="kay-test")
    return router, ontology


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


# --- require_type helper ----------------------------------------------------


def test_require_type_raises_unknown_type_with_registered_set(tmp_path: Path) -> None:
    _router, ontology = _setup(tmp_path)
    with pytest.raises(UnknownTypeError) as exc:
        require_type(ontology.schemas, "no_such_type")
    details = exc.value.details
    assert details["reason"] == "unknown_type"
    assert details["type"] == "no_such_type"
    assert details["registered"] == sorted(ontology.schemas)


def test_require_type_returns_schema_for_known_type(tmp_path: Path) -> None:
    _router, ontology = _setup(tmp_path)
    schema = require_type(ontology.schemas, "project")
    assert schema.name == "project"


# --- unknown type on a verb -------------------------------------------------


def test_ontology_store_get_unknown_type_lists_registered(tmp_path: Path) -> None:
    _router, ontology = _setup(tmp_path)
    with pytest.raises(UnknownTypeError) as exc:
        ontology.get("bogus")
    assert exc.value.details["reason"] == "unknown_type"
    assert "project" in exc.value.details["registered"]


def test_read_unregistered_type_raises_unknown_type(tmp_path: Path) -> None:
    router, ontology = _setup(tmp_path)
    with pytest.raises(UnknownTypeError) as exc:
        _run(router.read(type_="bogus", id_="x"))
    assert exc.value.details["reason"] == "unknown_type"
    assert exc.value.details["registered"] == sorted(ontology.schemas)


def test_read_registered_type_missing_entity_raises_not_found(tmp_path: Path) -> None:
    router, _ontology = _setup(tmp_path)
    # ``project`` is registered; id 999 does not exist → entity-not-found, NOT UnknownTypeError.
    with pytest.raises(NotFoundError) as exc:
        _run(router.read(type_="project", id_="999"))
    assert not isinstance(exc.value, UnknownTypeError)


# --- unknown download format ------------------------------------------------


def test_download_unknown_format_lists_allowed(tmp_path: Path) -> None:
    router, _ontology = _setup(tmp_path)
    _run(router.create(type_="project", id_="136", slug="a2kay", frontmatter={"title": "a2kay"}))
    _run(router.update(type_="project", id_="136", file_path=_drop(tmp_path, "only.png", b"ONE")))
    with pytest.raises(ValidationError) as exc:
        _run(router.download(type_="project", id_="136", name="only.png", format_="gzip"))
    assert exc.value.details["reason"] == "invalid_format"
    assert exc.value.details["allowed"] == ["bytes", "link"]
