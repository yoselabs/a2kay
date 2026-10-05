"""EntityRouter publishes a ChangeEvent at the post-commit seam (change-events)."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from a2kay.core.events import ChangeEvent, ChangeEventBus
from a2kay.core.typed_errors import IdExistsError
from a2kay.routers.entity import EntityRouter
from a2kay.services.validation import ValidationService
from tests._helpers import run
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


def _version(router: EntityRouter, ref: str) -> str:
    return run(router.read(ref=ref)).meta.version


def test_create_publishes_created(tmp_path: Path) -> None:
    router, seen = _router(tmp_path)
    run(router.create(type_="project", id_="1", title="P1"))
    assert len(seen) == 1
    ev = seen[0]
    assert (ev.op, ev.type_, ev.id) == ("created", "project", "1")
    assert ev.uri == "kay://entity/project/1"
    assert ev.old_uri is None


def test_update_publishes_updated(tmp_path: Path) -> None:
    router, seen = _router(tmp_path)
    run(router.create(type_="project", id_="1", title="P1"))
    run(router.update(ref="project/1", version=_version(router, "project/1"), title="P1b"))
    assert [e.op for e in seen] == ["created", "updated"]


def test_delete_publishes_deleted(tmp_path: Path) -> None:
    router, seen = _router(tmp_path)
    run(router.create(type_="project", id_="1", title="P1"))
    run(router.delete(ref="project/1", force=True))
    assert seen[-1].op == "deleted"
    assert seen[-1].uri == "kay://entity/project/1"


def test_reparent_publishes_one_updated_event_with_the_same_uri(tmp_path: Path) -> None:
    router, seen = _router(tmp_path)
    run(router.create(type_="project", id_="1", title="P1"))
    run(router.create(type_="project", id_="2", title="P2"))
    run(router.create(type_="decision", id_="5", parent="project/1", title="D"))
    seen.clear()
    # Reparenting is id-preserving (ADR 0026/0030) and is an update (mcp-wire-v2): identity
    # is unchanged, so the one event carries the same uri.
    run(router.update(ref="decision/5", version=_version(router, "decision/5"), parent="project/2"))
    assert [(e.op, e.uri) for e in seen] == [("updated", "kay://entity/decision/5")]


def test_rejected_write_publishes_nothing(tmp_path: Path) -> None:
    router, seen = _router(tmp_path)
    run(router.create(type_="project", id_="1", title="P1"))
    seen.clear()
    # A duplicate id is refused before commit → no event.
    with pytest.raises(IdExistsError):
        run(router.create(type_="project", id_="1", title="dupe"))
    assert seen == []


def test_no_bus_is_a_noop(tmp_path: Path) -> None:
    v = build_vault(tmp_path)
    layout, ontology, graph = v.layout, v.ontology, v.graph
    validation = ValidationService(schemas=ontology, ref_resolver=graph)
    router = EntityRouter(vault_root=layout.vault_root, ontology=ontology, validation=validation, graph=graph, instance="kay-test")
    # No events bus wired → create still succeeds.
    result = run(router.create(type_="project", id_="1", title="P1"))
    assert result.ref == "project/1"


def test_an_unchanged_update_publishes_nothing_and_reports_no_change(tmp_path: Path) -> None:
    """An agent re-sending its own output is not an edit.

    Before the store, an identical `entity.update` rewrote the file, re-derived every
    index and published an `updated` event — which a job trigger could fire on, letting a
    regen job re-run on content it had just written itself. The verb also had no way to
    tell its caller that nothing happened.
    """
    router, seen = _router(tmp_path)
    run(router.create(type_="project", id_="1", title="P1"))
    seen.clear()
    first = run(router.update(ref="project/1", version=_version(router, "project/1"), fields={"status": "open"}))
    assert first.changed is True
    assert [e.op for e in seen] == ["updated"]

    seen.clear()
    again = run(router.update(ref="project/1", version=_version(router, "project/1"), fields={"status": "open"}))
    assert again.changed is False
    assert seen == []
    assert again.version == first.version, "an unchanged write must not bump the version"
