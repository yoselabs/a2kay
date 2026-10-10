"""OKF ``type:`` frontmatter persistence (okf-type-rename, entity-crud delta).

Entities self-declare ``type:`` in frontmatter so an external OKF tool can read
the vault directly. ``create`` persists it; a reparenting ``update`` rewrites it to the new
path-inferred type; ``update`` leaves it untouched. Path-inference stays
authoritative — the stored ``type:`` is a declared mirror, never the source of
truth (read/index still derive the type from the path).
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import pytest

from a2kay.core import frontmatter_io
from a2kay.core.uri import ref as entity_ref
from a2kay.routers.entity import EntityRouter
from a2kay.services.validation import ValidationService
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


def _fm(layout: VaultLayout, rel: str) -> dict:
    return frontmatter_io.read(layout.vault_root / rel).frontmatter


def _rel(router: EntityRouter, ref: str) -> str:
    """Where the entity's file is now — the operator's `admin locate`, never on the wire."""
    type_, _, id_ = ref.partition("/")
    return router._store.locate(entity_ref(type_, id_))


def _version(router: EntityRouter, ref: str) -> str:
    return run(router.read(ref=ref)).meta.version


@pytest.mark.parametrize(
    ("type_", "kwargs"),
    [
        pytest.param("project", {"id_": "137", "title": "Example"}, id="project"),
        pytest.param("note", {"title": "Hello", "body": "hi"}, id="note"),
    ],
)
def test_create_persists_type_into_frontmatter(tmp_path: Path, type_: str, kwargs: dict[str, Any]) -> None:
    router, layout = _setup(tmp_path)
    out = run(router.create(type_=type_, **kwargs))
    fm = _fm(layout, _rel(router, out.ref))
    assert fm["type"] == type_
    assert "kind" not in fm


def test_update_leaves_type_untouched(tmp_path: Path) -> None:
    router, layout = _setup(tmp_path)
    created = run(router.create(type_="project", id_="137", title="Example"))
    run(router.update(ref="project/137", version=_version(router, "project/137"), fields={"status": "open"}))
    fm = _fm(layout, _rel(router, created.ref))
    assert fm["type"] == "project"
    assert fm["status"] == "open"


def test_reparenting_rewrites_type_to_path_inferred(tmp_path: Path) -> None:
    """A reparent re-derives ``type:`` from the new path; a stale declaration is corrected."""
    router, layout = _setup(tmp_path)
    run(router.create(type_="project", id_="100", title="Parent"))
    run(router.create(type_="artifact", title="Movee"))

    # Corrupt the declared type on disk, then reparent: the rewrite must restore the
    # path-inferred type (path wins), independent of the stale declaration.
    movee_rel = _rel(router, "artifact/movee")
    doc = frontmatter_io.read(layout.vault_root / movee_rel)
    frontmatter_io.write(layout.vault_root / movee_rel, doc.__class__(frontmatter={**doc.frontmatter, "type": "note"}, body=doc.body))

    run(router.update(ref="artifact/movee", version=_version(router, "artifact/movee"), parent="project/100"))
    rel = _rel(router, "artifact/movee")
    assert rel.startswith("Projects/100-parent/")
    assert _fm(layout, rel)["type"] == "artifact"
