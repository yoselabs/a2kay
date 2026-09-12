"""EntityRouter publishes a ChangeEvent at the post-commit seam (change-events)."""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING

import pytest

from a2kay.bootstrap.install import install_bootstrap
from a2kay.core.events import ChangeEvent, ChangeEventBus
from a2kay.core.layout import VaultLayout
from a2kay.core.typed_errors import ValidationError
from a2kay.routers.entity import EntityRouter
from a2kay.services.graph_store import GraphStore
from a2kay.services.ontology_store import OntologyStore
from a2kay.services.validation import ValidationService

if TYPE_CHECKING:
    from pathlib import Path


def _router(tmp_path: Path) -> tuple[EntityRouter, list[ChangeEvent]]:
    layout = VaultLayout.resolve("kay-test", tmp_path / "vault", tmp_path / "config")
    layout.scaffold_config()
    layout.ensure_derived()
    install_bootstrap(layout, pack="k")
    ontology = OntologyStore(dir_=layout.ontology_dir, vault=layout.vault_root)
    ontology.load()
    graph = GraphStore.open(layout.graph_db)
    validation = ValidationService(schemas=ontology.schemas, ref_resolver=graph)
    seen: list[ChangeEvent] = []
    bus = ChangeEventBus()
    bus.subscribe(seen.append)
    router = EntityRouter(
        vault_root=layout.vault_root,
        ontology=ontology,
        validation=validation,
        graph=graph,
        instance="kay-test",
        events=bus,
    )
    return router, seen


def _run(coro):
    return asyncio.run(coro)


def test_create_publishes_created(tmp_path: Path) -> None:
    router, seen = _router(tmp_path)
    _run(router.create(type_="project", id_="1", slug="p1", frontmatter={"title": "P1"}))
    assert len(seen) == 1
    ev = seen[0]
    assert (ev.op, ev.type_, ev.id) == ("created", "project", "1")
    assert ev.uri == "kay://entity/project/1"
    assert ev.old_uri is None


def test_update_publishes_updated(tmp_path: Path) -> None:
    router, seen = _router(tmp_path)
    _run(router.create(type_="project", id_="1", slug="p1", frontmatter={"title": "P1"}))
    _run(router.update(type_="project", id_="1", frontmatter={"title": "P1b"}))
    assert [e.op for e in seen] == ["created", "updated"]


def test_delete_publishes_deleted(tmp_path: Path) -> None:
    router, seen = _router(tmp_path)
    _run(router.create(type_="project", id_="1", slug="p1", frontmatter={"title": "P1"}))
    _run(router.delete(type_="project", id_="1", force=True))
    assert seen[-1].op == "deleted"
    assert seen[-1].uri == "kay://entity/project/1"


def test_move_publishes_moved_with_old_uri(tmp_path: Path) -> None:
    router, seen = _router(tmp_path)
    _run(router.create(type_="project", id_="1", slug="p1", frontmatter={"title": "P1"}))
    seen.clear()
    # Move is id-preserving (ADR 0026/0030): identity is unchanged, so uri == old_uri.
    _run(router.move(type_="project", id_="1"))
    moved = seen[-1]
    assert moved.op == "moved"
    assert moved.uri == "kay://entity/project/1"
    assert moved.old_uri == "kay://entity/project/1"


def test_rejected_write_publishes_nothing(tmp_path: Path) -> None:
    router, seen = _router(tmp_path)
    _run(router.create(type_="project", id_="1", slug="p1", frontmatter={"title": "P1"}))
    seen.clear()
    # A duplicate id is refused before commit → no event.
    with pytest.raises(ValidationError):
        _run(router.create(type_="project", id_="1", slug="p1", frontmatter={"title": "dupe"}))
    assert seen == []


def test_no_bus_is_a_noop(tmp_path: Path) -> None:
    layout = VaultLayout.resolve("kay-test", tmp_path / "vault", tmp_path / "config")
    layout.scaffold_config()
    layout.ensure_derived()
    install_bootstrap(layout, pack="k")
    ontology = OntologyStore(dir_=layout.ontology_dir, vault=layout.vault_root)
    ontology.load()
    graph = GraphStore.open(layout.graph_db)
    validation = ValidationService(schemas=ontology.schemas, ref_resolver=graph)
    router = EntityRouter(vault_root=layout.vault_root, ontology=ontology, validation=validation, graph=graph, instance="kay-test")
    # No events bus wired → create still succeeds.
    result = _run(router.create(type_="project", id_="1", slug="p1", frontmatter={"title": "P1"}))
    assert result.uri == "kay://entity/project/1"
