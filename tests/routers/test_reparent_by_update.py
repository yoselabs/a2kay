"""Reparenting is an update (entity-crud "Reparenting is an update").

``update(ref, version, parent=…)`` places the entity under the new parent. It keeps the
entity's ``ref`` and its links — links are id-anchored, so no referrer is rewritten — and
the result carries no path. A stale ``version`` on an update whose only change is the
parent is refused like any other stale write (optimistic-concurrency). Those promises are
scenarios: `tests/usecases/entities/move_an_entity.feature` and `fix_a_stale_write.feature`.

The relocation moves what the type's shape says it owns, and nothing more. ``_relocate``
once decided container-ness by comparing filenames, and since reparenting keeps the
basename, every ``{parent_path}``-rooted LEAF looked folder-rooted: the directory holding
it — with every sibling in it — was moved instead of the file. The kernel pack declares
both shapes under ``{parent_path}``: ``artifact`` is ``{parent_path}/artifacts/{slug}.md``
(leaf) and ``register`` is ``{parent_path}/registers/{slug}/README.md`` (container).
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from a2kay.routers.entity import EntityRouter
from a2kay.services.validation import ValidationService
from tests._helpers import run
from tests.conftest import build_vault

if TYPE_CHECKING:
    from pathlib import Path


def _setup(tmp_path: Path) -> tuple[EntityRouter, Path]:
    v = build_vault(tmp_path, pack="kernel")
    validation = ValidationService(schemas=v.ontology, ref_resolver=v.graph)
    entity = EntityRouter(vault_root=v.layout.vault_root, ontology=v.ontology, validation=validation, graph=v.graph, instance="kay-test")
    run(entity.create(type_="project", id_="alpha", title="Alpha"))
    run(entity.create(type_="project", id_="beta", title="Beta"))
    return entity, v.layout.vault_root


def _reparent(entity: EntityRouter, ref: str, parent: str) -> None:
    version = run(entity.read(ref=ref)).meta.version
    run(entity.update(ref=ref, version=version, parent=parent))


# --- the shape decides what moves --------------------------------------------------


def test_reparenting_a_leaf_into_an_occupied_directory_works(tmp_path: Path) -> None:
    """The same bug's second face: with a directory already at the destination the
    directory-level ``replace`` fails mid-verb instead of carrying siblings."""
    entity, root = _setup(tmp_path)
    run(entity.create(type_="artifact", id_="deck", title="Deck", parent="project/alpha"))
    run(entity.create(type_="artifact", id_="brief", title="Brief", parent="project/beta"))

    _reparent(entity, "artifact/deck", "project/beta")

    assert (root / "Projects/beta/artifacts/deck.md").exists()
    assert (root / "Projects/beta/artifacts/brief.md").exists()


def test_reparenting_a_container_carries_its_nested_children(tmp_path: Path) -> None:
    entity, root = _setup(tmp_path)
    run(entity.create(type_="register", id_="risks", title="Risks", parent="project/alpha"))
    nested = root / "Projects/alpha/registers/risks/notes.md"
    nested.write_text("nested\n")

    _reparent(entity, "register/risks", "project/beta")

    assert (root / "Projects/beta/registers/risks/README.md").exists()
    assert (root / "Projects/beta/registers/risks/notes.md").read_text() == "nested\n"
    assert not (root / "Projects/alpha/registers/risks").exists()
