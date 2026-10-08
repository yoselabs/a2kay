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

from typing import TYPE_CHECKING

import pytest

from a2kay.core.typed_errors import A2KayError, NotFoundError, UnknownTypeError
from a2kay.routers.entity import EntityRouter
from a2kay.services.ontology_store import OntologyStore, require_type
from a2kay.services.validation import ValidationService
from a2kay.wire.models import Attach
from tests._helpers import run
from tests.conftest import build_vault

if TYPE_CHECKING:
    from pathlib import Path


def _setup(tmp_path: Path) -> tuple[EntityRouter, OntologyStore]:
    v = build_vault(tmp_path)
    layout, ontology, graph = v.layout, v.ontology, v.graph
    validation = ValidationService(schemas=ontology, ref_resolver=graph)
    router = EntityRouter(vault_root=layout.vault_root, ontology=ontology, validation=validation, graph=graph, instance="kay-test")
    return router, ontology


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
    assert exc.value.code == "unknown_type"
    assert "reason" not in details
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
    assert exc.value.code == "unknown_type"
    assert "project" in exc.value.details["registered"]


def test_create_unregistered_type_raises_unknown_type(tmp_path: Path) -> None:
    router, ontology = _setup(tmp_path)
    with pytest.raises(UnknownTypeError) as exc:
        run(router.create(type_="bogus", title="x"))
    assert exc.value.code == "unknown_type"
    assert exc.value.details["registered"] == sorted(ontology.schemas)


def test_read_registered_type_missing_entity_raises_not_found(tmp_path: Path) -> None:
    router, _ontology = _setup(tmp_path)
    # ``project`` is registered; id 999 does not exist → entity-not-found, NOT UnknownTypeError.
    with pytest.raises(NotFoundError) as exc:
        run(router.read(ref="project/999"))
    assert not isinstance(exc.value, UnknownTypeError)


# --- unknown download format ------------------------------------------------


def test_attachment_unknown_format_lists_allowed(tmp_path: Path) -> None:
    router, _ontology = _setup(tmp_path)
    run(router.create(type_="project", id_="136", title="a2kay"))
    version = run(router.read(ref="project/136")).meta.version
    run(router.update(ref="project/136", version=version, attach=Attach(local_file=_drop(tmp_path, "only.png", b"ONE"))))
    with pytest.raises(A2KayError) as exc:
        run(router.attachment(ref="project/136", name="only.png", format_="gzip"))
    assert exc.value.code == "invalid_argument"
    assert exc.value.details["allowed"] == ["bytes", "link", "text"]
