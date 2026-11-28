"""Admin writes to entities are entity writes (ADR 0037, a2kay-foc): through the store's
single-writer scope and reindex, with a change event per entity changed."""

from __future__ import annotations

from typing import TYPE_CHECKING

from a2kay.core.events import ChangeEvent, ChangeEventBus
from a2kay.routers.admin import AdminRouter
from a2kay.services.validation import ValidationService
from tests._helpers import run
from tests.conftest import build_vault

if TYPE_CHECKING:
    from pathlib import Path

    from a2kay.routers.entity import EntityRouter
    from tests.conftest import Vault


def _setup(tmp_path: Path) -> tuple[AdminRouter, EntityRouter, Vault, list[ChangeEvent]]:
    v = build_vault(tmp_path)
    bus = ChangeEventBus()
    seen: list[ChangeEvent] = []
    bus.subscribe(seen.append)
    validation = ValidationService(schemas=v.ontology, ref_resolver=v.graph)
    entity = v.entity_router()
    admin = AdminRouter(layout=v.layout, ontology=v.ontology, graph=v.graph, events=bus, validation=validation)
    return admin, entity, v, seen


def test_setting_the_profile_publishes_and_reindexes(tmp_path: Path) -> None:
    admin, _, v, seen = _setup(tmp_path)
    run(admin.profile_set(body="# Me\n\nI build things.\n", frontmatter={"title": "Robin Vale"}))
    run(admin.profile_set(body="# Me\n\nI build more things.\n"))
    assert [(e.type_, e.id, e.op) for e in seen] == [("profile", "me", "created"), ("profile", "me", "updated")]
    node = v.graph.get_node("kay://entity/profile/me")
    assert node is not None
    assert node.title == "Robin Vale"


def test_setting_the_same_profile_again_changes_nothing(tmp_path: Path) -> None:
    admin, _, _, seen = _setup(tmp_path)
    run(admin.profile_set(body="# Me\n", frontmatter={"title": "Robin Vale"}))
    again = run(admin.profile_set(body="# Me\n", frontmatter={"title": "Robin Vale"}))
    assert again.written is False
    assert [e.op for e in seen] == ["created"]


def test_resync_publishes_per_changed_entity_and_leaves_non_entities_alone(tmp_path: Path) -> None:
    admin, entity, v, seen = _setup(tmp_path)
    run(entity.create(type_="project", id_="199", title="Stale", body="Notes.\n"))
    run(entity.create(type_="note", id_="n1", title="N", body="See [[project/199|Stale]] here.\n"))
    version = run(entity.read(ref="project/199", section="*")).meta.version
    run(entity.update(ref="project/199", version=version, title="Real Title"))
    loose = "Scratch/loose.md"
    v.write(loose, "---\ntitle: loose\n---\nSee [[project/199|Stale]].\n")
    run(admin.reindex())
    seen.clear()

    result = run(admin.resync_link_names())
    assert (result.links_updated, result.files_changed, result.skipped_non_entity) == (1, 1, 1)
    assert [(e.type_, e.id, e.op) for e in seen] == [("note", "n1", "updated")]
    assert "Stale" in (v.layout.vault_root / loose).read_text(encoding="utf-8")
