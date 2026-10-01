"""EntityRouter publishes a ChangeEvent at the post-commit seam (change-events)."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from a2kay.core.events import ChangeEvent, ChangeEventBus
from a2kay.core.typed_errors import ValidationError
from a2kay.routers.entity import EntityRouter
from a2kay.services.validation import ValidationService
from tests._helpers import latest, run
from tests.conftest import build_vault

if TYPE_CHECKING:
    from pathlib import Path


def _router(tmp_path: Path) -> tuple[EntityRouter, list[ChangeEvent]]:
    v = build_vault(tmp_path)
    layout, ontology, graph = v.layout, v.ontology, v.graph
    validation = ValidationService(schemas=ontology, ref_resolver=graph)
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


def test_create_publishes_created(tmp_path: Path) -> None:
    router, seen = _router(tmp_path)
    run(router.create(type_="project", id_="1", slug="p1", frontmatter={"title": "P1"}))
    assert len(seen) == 1
    ev = seen[0]
    assert (ev.op, ev.type_, ev.id) == ("created", "project", "1")
    assert ev.uri == "kay://entity/project/1"
    assert ev.old_uri is None


def test_update_publishes_updated(tmp_path: Path) -> None:
    router, seen = _router(tmp_path)
    run(router.create(type_="project", id_="1", slug="p1", frontmatter={"title": "P1"}))
    run(router.update(type_="project", id_="1", version=latest(router, "project", "1"), frontmatter={"title": "P1b"}))
    assert [e.op for e in seen] == ["created", "updated"]


def test_delete_publishes_deleted(tmp_path: Path) -> None:
    router, seen = _router(tmp_path)
    run(router.create(type_="project", id_="1", slug="p1", frontmatter={"title": "P1"}))
    run(router.delete(type_="project", id_="1", force=True))
    assert seen[-1].op == "deleted"
    assert seen[-1].uri == "kay://entity/project/1"


def test_move_publishes_moved_with_old_uri(tmp_path: Path) -> None:
    router, seen = _router(tmp_path)
    run(router.create(type_="project", id_="1", slug="p1", frontmatter={"title": "P1"}))
    seen.clear()
    # Move is id-preserving (ADR 0026/0030): identity is unchanged, so uri == old_uri.
    run(router.move(type_="project", id_="1"))
    moved = seen[-1]
    assert moved.op == "moved"
    assert moved.uri == "kay://entity/project/1"
    assert moved.old_uri == "kay://entity/project/1"


def test_rejected_write_publishes_nothing(tmp_path: Path) -> None:
    router, seen = _router(tmp_path)
    run(router.create(type_="project", id_="1", slug="p1", frontmatter={"title": "P1"}))
    seen.clear()
    # A duplicate id is refused before commit → no event.
    with pytest.raises(ValidationError):
        run(router.create(type_="project", id_="1", slug="p1", frontmatter={"title": "dupe"}))
    assert seen == []


def test_no_bus_is_a_noop(tmp_path: Path) -> None:
    v = build_vault(tmp_path)
    layout, ontology, graph = v.layout, v.ontology, v.graph
    validation = ValidationService(schemas=ontology, ref_resolver=graph)
    router = EntityRouter(vault_root=layout.vault_root, ontology=ontology, validation=validation, graph=graph, instance="kay-test")
    # No events bus wired → create still succeeds.
    result = run(router.create(type_="project", id_="1", slug="p1", frontmatter={"title": "P1"}))
    assert result.uri == "kay://entity/project/1"


def test_an_unchanged_update_publishes_nothing_and_reports_no_change(tmp_path: Path) -> None:
    """An agent re-sending its own output is not an edit.

    Before the store, an identical `entity.update` rewrote the file, re-derived every
    index and published an `updated` event — which a job trigger could fire on, letting a
    regen job re-run on content it had just written itself. The verb also had no way to
    tell its caller that nothing happened.
    """
    router, seen = _router(tmp_path)
    run(router.create(type_="project", id_="1", slug="p1", frontmatter={"title": "P1"}))
    seen.clear()
    first = run(router.update(type_="project", id_="1", version=latest(router, "project", "1"), frontmatter={"status": "open"}))
    assert first.changed is True
    assert [e.op for e in seen] == ["updated"]

    seen.clear()
    again = run(router.update(type_="project", id_="1", version=latest(router, "project", "1"), frontmatter={"status": "open"}))
    assert again.changed is False
    assert seen == []
    assert again.version == first.version, "an unchanged write must not bump the version"
