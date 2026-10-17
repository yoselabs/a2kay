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
from tests._helpers import latest, run

if TYPE_CHECKING:
    from a2kay.core.layout import VaultLayout
    from a2kay.routers.entity import EntityRouter
    from tests.conftest import Vault


def _fm(layout: VaultLayout, rel: str) -> dict:
    return frontmatter_io.read(layout.vault_root / rel).frontmatter


def _rel(router: EntityRouter, ref: str) -> str:
    """Where the entity's file is now — the operator's `admin locate`, never on the wire."""
    type_, _, id_ = ref.partition("/")
    return router._store.locate(entity_ref(type_, id_))


@pytest.mark.parametrize(
    ("type_", "kwargs"),
    [
        pytest.param("project", {"id_": "137", "title": "Example", "body": "Notes."}, id="project"),
        pytest.param("note", {"title": "Hello", "body": "hi"}, id="note"),
    ],
)
def test_create_persists_type_into_frontmatter(vault: Vault, type_: str, kwargs: dict[str, Any]) -> None:
    router, layout = vault.entity_router(), vault.layout
    out = run(router.create(type_=type_, **kwargs))
    fm = _fm(layout, _rel(router, out.ref))
    assert fm["type"] == type_
    assert "kind" not in fm


def test_update_leaves_type_untouched(vault: Vault) -> None:
    router, layout = vault.entity_router(), vault.layout
    created = run(router.create(type_="project", id_="137", title="Example", body="Notes.\n"))
    run(router.update(ref="project/137", version=latest(router, "project/137"), fields={"status": "open"}))
    fm = _fm(layout, _rel(router, created.ref))
    assert fm["type"] == "project"
    assert fm["status"] == "open"


def test_reparenting_rewrites_type_to_path_inferred(vault: Vault) -> None:
    """A reparent re-derives ``type:`` from the new path; a stale declaration is corrected."""
    router, layout = vault.entity_router(), vault.layout
    run(router.create(type_="project", id_="100", title="Parent", body="Notes.\n"))
    run(router.create(type_="artifact", title="Movee"))

    # Corrupt the declared type on disk, then reparent: the rewrite must restore the
    # path-inferred type (path wins), independent of the stale declaration.
    movee_rel = _rel(router, "artifact/movee")
    doc = frontmatter_io.read(layout.vault_root / movee_rel)
    frontmatter_io.write(layout.vault_root / movee_rel, doc.__class__(frontmatter={**doc.frontmatter, "type": "note"}, body=doc.body))

    run(router.update(ref="artifact/movee", version=latest(router, "artifact/movee"), parent="project/100"))
    rel = _rel(router, "artifact/movee")
    assert rel.startswith("Projects/100-parent/")
    assert _fm(layout, rel)["type"] == "artifact"
