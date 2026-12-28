from __future__ import annotations

from typing import TYPE_CHECKING

from a2kay.core.sensitivity import FULL
from tests._helpers import run
from tests._vault import add_timeline_companion
from tests.conftest import build_vault

if TYPE_CHECKING:
    from pathlib import Path

    from a2kay.routers.entity import EntityRouter
    from a2kay.services.graph.store import GraphStore


def _setup(tmp_path: Path) -> tuple[EntityRouter, GraphStore, Path]:
    v = build_vault(tmp_path, plugin="kernel")
    add_timeline_companion(v.ontology)
    entity = v.entity_router()
    return entity, v.graph, v.layout.vault_root


def test_create_indexes_the_companions_it_emitted(tmp_path: Path) -> None:
    entity, graph, root = _setup(tmp_path)
    out = run(entity.create(type_="project", id_="alpha", title="Alpha", body="Notes.\n"))

    assert out.emitted, "precondition: this type auto-emits a companion"
    for ref in out.emitted:
        node = graph.get_node(f"kay://entity/{ref}")
        assert node is not None, f"{ref} was written and never indexed"
        assert node.path, ref
        assert (root / node.path).exists(), node.path


def test_reparenting_a_container_reindexes_its_descendants(tmp_path: Path) -> None:
    entity, graph, _root = _setup(tmp_path)
    run(entity.create(type_="project", id_="alpha", title="Alpha", body="Notes.\n"))
    run(entity.create(type_="project", id_="beta", title="Beta", body="Notes.\n"))
    run(entity.create(type_="list", id_="risks", title="Risks", parent="project/alpha", body="Notes.\n"))
    run(entity.create(type_="list_item", id_="1", title="Pick", parent="list/risks", body="Notes.\n"))

    version = run(entity.read(ref="list/risks")).meta.version
    run(entity.update(ref="list/risks", version=version, parent="project/beta"))

    stale = [n.path for n in graph.all_nodes(visibility=FULL) if n.path and n.path.startswith("Projects/alpha/lists/")]
    assert stale == [], f"nodes still indexed at paths that no longer exist: {stale}"
    item = graph.get_node("kay://entity/list_item/1")
    assert item is not None
    assert item.path == "Projects/beta/lists/risks/0001-pick.md", item.path
