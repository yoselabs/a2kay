from __future__ import annotations

from typing import TYPE_CHECKING

from tests._helpers import run
from tests.conftest import build_vault

if TYPE_CHECKING:
    from pathlib import Path

    from a2kay.routers.entity import EntityRouter


def _setup(tmp_path: Path) -> tuple[EntityRouter, Path]:
    v = build_vault(tmp_path, plugin="kernel")
    entity = v.entity_router()
    run(entity.create(type_="project", id_="alpha", title="Alpha", body="Notes.\n"))
    run(entity.create(type_="project", id_="beta", title="Beta", body="Notes.\n"))
    return entity, v.layout.vault_root


def _reparent(entity: EntityRouter, ref: str, parent: str) -> None:
    version = run(entity.read(ref=ref)).meta.version
    run(entity.update(ref=ref, version=version, parent=parent))


def test_reparenting_a_leaf_into_an_occupied_directory_works(tmp_path: Path) -> None:
    entity, root = _setup(tmp_path)
    run(entity.create(type_="doc", id_="deck", title="Deck", parent="project/alpha"))
    run(entity.create(type_="doc", id_="brief", title="Brief", parent="project/beta"))

    _reparent(entity, "doc/deck", "project/beta")

    assert (root / "Projects/beta/docs/deck.md").exists()
    assert (root / "Projects/beta/docs/brief.md").exists()


def test_reparenting_a_container_carries_its_nested_children(tmp_path: Path) -> None:
    entity, root = _setup(tmp_path)
    run(entity.create(type_="list", id_="risks", title="Risks", parent="project/alpha", body="Notes.\n"))
    nested = root / "Projects/alpha/lists/risks/notes.md"
    nested.write_text("nested\n")

    _reparent(entity, "list/risks", "project/beta")

    assert (root / "Projects/beta/lists/risks/README.md").exists()
    assert (root / "Projects/beta/lists/risks/notes.md").read_text() == "nested\n"
    assert not (root / "Projects/alpha/lists/risks").exists()
