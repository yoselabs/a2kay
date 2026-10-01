"""OKF ``type:`` frontmatter persistence (okf-type-rename, entity-crud delta).

Entities self-declare ``type:`` in frontmatter so an external OKF tool can read
the vault directly. ``create`` persists it; ``move`` rewrites it to the new
path-inferred type; ``update`` leaves it untouched. Path-inference stays
authoritative — the stored ``type:`` is a declared mirror, never the source of
truth (read/index still derive the type from the path).
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from a2kay.core import frontmatter_io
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


def _fm(layout: VaultLayout, rel: str) -> dict:
    return frontmatter_io.read(layout.vault_root / rel).frontmatter


def test_create_persists_type_into_frontmatter(tmp_path: Path) -> None:
    router, layout = _setup(tmp_path)
    out = run(router.create(type_="project", id_="137", slug="example", frontmatter={"title": "Example"}))
    fm = _fm(layout, out.path)
    assert fm["type"] == "project"
    assert "kind" not in fm


def test_create_note_persists_type(tmp_path: Path) -> None:
    router, layout = _setup(tmp_path)
    out = run(router.create(type_="note", slug="hello", frontmatter={"title": "Hello"}, body="hi"))
    assert _fm(layout, out.path)["type"] == "note"


def test_update_leaves_type_untouched(tmp_path: Path) -> None:
    router, layout = _setup(tmp_path)
    created = run(router.create(type_="project", id_="137", slug="example", frontmatter={"title": "Example"}))
    run(router.update(type_="project", id_="137", version=latest(router, "project", "137"), frontmatter={"status": "open"}))
    fm = _fm(layout, created.path)
    assert fm["type"] == "project"
    assert fm["status"] == "open"


def test_move_rewrites_type_to_path_inferred(tmp_path: Path) -> None:
    """A move re-derives ``type:`` from the new path; a stale declaration is corrected."""
    router, layout = _setup(tmp_path)
    run(router.create(type_="project", id_="100", slug="parent", frontmatter={"title": "Parent"}))
    run(router.create(type_="project", id_="200", slug="movee", frontmatter={"title": "Movee"}))

    # Corrupt the declared type on disk, then move: the rewrite must restore the
    # path-inferred type (path wins), independent of the stale declaration.
    movee_rel = "Projects/200-movee/README.md"
    doc = frontmatter_io.read(layout.vault_root / movee_rel)
    frontmatter_io.write(layout.vault_root / movee_rel, doc.__class__(frontmatter={**doc.frontmatter, "type": "note"}, body=doc.body))

    result = run(router.move(type_="project", id_="200", new_parent="100"))
    assert _fm(layout, result.new_path)["type"] == "project"
