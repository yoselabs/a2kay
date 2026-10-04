"""The wire keeps its shape while the entity is fields and meta (entity-is-fields-and-meta D9).

`entity.create`/`update`/`read` still speak a `frontmatter` mapping and a `path`. The
router splits the mapping into fields, a `created` seed and projection state on the way
in, and assembles it from fields and meta on the way out. Five things a client can see
differ from before, and each is pinned here.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from a2kay.core import frontmatter_io
from a2kay.core.events import ChangeEventBus
from a2kay.core.typed_errors import InvalidArgumentError, ServerOwnedKeyError, VersionConflictError
from a2kay.routers.entity import EntityRouter
from a2kay.services.validation import ValidationService
from tests._helpers import run
from tests.conftest import build_vault

if TYPE_CHECKING:
    from pathlib import Path

    from a2kay.wire.models import EntityRead


def _router(tmp_path: Path) -> tuple[EntityRouter, Path]:
    v = build_vault(tmp_path)
    validation = ValidationService(schemas=v.ontology, ref_resolver=v.graph)
    router = EntityRouter(vault_root=v.layout.vault_root, ontology=v.ontology, validation=validation, graph=v.graph, instance="t")
    run(router.create(type_="project", id_="7", frontmatter={"title": "Acme"}))
    return router, v.layout.vault_root


def _read(router: EntityRouter, type_: str = "project", id_: str = "7") -> EntityRead:
    return run(router.read(type_=type_, id_=id_))


# --- in -----------------------------------------------------------------------------


def test_type_id_and_updated_are_dropped_and_created_seeds(tmp_path: Path) -> None:
    router, _ = _router(tmp_path)
    run(
        router.create(
            type_="project",
            id_="8",
            frontmatter={
                "title": "Fabrikam",
                "type": "note",
                "id": "99",
                "updated": "1999-01-01T00:00:00Z",
                "created": "2024-05-06T07:08:09Z",
            },
        )
    )
    read = _read(router, id_="8")
    assert read.type == "project"
    assert read.id == "8"
    assert read.frontmatter["created"] == "2024-05-06T07:08:09Z"
    assert read.frontmatter["updated"] != "1999-01-01T00:00:00Z"


def test_projection_keys_become_projection_state(tmp_path: Path) -> None:
    router, _ = _router(tmp_path)
    run(router.create(type_="artifact", id_="deck", parent="project/7", frontmatter={"title": "Deck"}))
    run(
        router.update(
            type_="artifact",
            id_="deck",
            version=_read(router, "artifact", "deck").version,
            frontmatter={"projection_status": "done", "projection": {"engine": "markitdown", "fidelity": "high"}},
        )
    )
    read = _read(router, "artifact", "deck")
    assert read.meta["projection"] == {"status": "done", "engine": "markitdown", "fidelity": "high"}
    assert read.frontmatter["projection_status"] == "done"


def test_a_parent_on_update_is_refused(tmp_path: Path) -> None:
    router, _ = _router(tmp_path)
    with pytest.raises(ServerOwnedKeyError, match="server_owned_key"):
        run(router.update(type_="project", id_="7", version=_read(router).version, frontmatter={"parent": "project/8"}))


def test_a_created_on_update_is_dropped(tmp_path: Path) -> None:
    router, _ = _router(tmp_path)
    before = _read(router).frontmatter["created"]
    run(
        router.update(
            type_="project", id_="7", version=_read(router).version, frontmatter={"created": "2001-01-01T00:00:00Z", "status": "x"}
        )
    )
    assert _read(router).frontmatter["created"] == before


def test_a_slug_names_a_slug_named_kind(tmp_path: Path) -> None:
    router, _ = _router(tmp_path)
    created = run(router.create(type_="artifact", slug="deck", parent="project/7", frontmatter={"title": "Pitch deck"}))
    assert created.id == "deck"


def test_args_other_than_parent_are_refused(tmp_path: Path) -> None:
    router, _ = _router(tmp_path)
    with pytest.raises(InvalidArgumentError, match="args_unexpected_keys"):
        run(router.create(type_="decision", args={"parent": "project/7", "n": 3}, frontmatter={"title": "X"}))


# --- out ----------------------------------------------------------------------------


def test_frontmatter_lists_fields_then_server_owned_keys(tmp_path: Path) -> None:
    """Difference 1: key order."""
    router, _ = _router(tmp_path)
    keys = list(_read(router).frontmatter)
    owned = ["type", "created", "updated"]
    assert keys[-len(owned) :] == owned
    assert keys[0] == "title"


def test_frontmatter_carries_no_id(tmp_path: Path) -> None:
    """Difference 2: the id is the result's own `id`, for every kind."""
    router, _ = _router(tmp_path)
    run(router.create(type_="artifact", id_="deck", parent="project/7", frontmatter={"title": "Deck"}))
    read = _read(router, "artifact", "deck")
    assert "id" not in read.frontmatter
    assert read.id == "deck"


def test_an_unreadable_timestamp_is_absent(tmp_path: Path) -> None:
    """Difference 3."""
    router, vault = _router(tmp_path)
    path = vault / _read(router).path
    doc = frontmatter_io.read(path)
    frontmatter_io.write(path, doc.with_frontmatter({**doc.frontmatter, "created": "last spring"}))
    assert "created" not in _read(router).frontmatter


def test_a_numbered_kinds_name_comes_from_the_title(tmp_path: Path) -> None:
    """Difference 4: a `slug` unlike the title names nothing for a numbered kind."""
    router, _ = _router(tmp_path)
    created = run(router.create(type_="project", id_="9", slug="something-else", frontmatter={"title": "Contoso"}))
    assert created.path == "Projects/009-contoso/README.md"


def test_an_empty_attachments_list_shows_no_meta(tmp_path: Path) -> None:
    """Difference 5."""
    router, vault = _router(tmp_path)
    path = vault / _read(router).path
    doc = frontmatter_io.read(path)
    frontmatter_io.write(path, doc.with_frontmatter({**doc.frontmatter, "attachments": []}))
    assert "attachments" not in _read(router).meta


def test_path_is_where_the_entity_is(tmp_path: Path) -> None:
    router, vault = _router(tmp_path)
    path = _read(router).path
    assert path == "Projects/007-acme/README.md"
    assert (vault / path).is_file()


# --- the meta envelope (read-enrichers, replaced) -------------------------------------


def test_the_envelope_carries_only_defaults_when_nothing_else_applies(tmp_path: Path) -> None:
    router, _ = _router(tmp_path)
    assert _read(router).meta == {"defaulted": ["status", "horizon"]}


def test_the_envelope_lists_attachments(tmp_path: Path) -> None:
    router, _ = _router(tmp_path)
    src = tmp_path / "brief.txt"
    src.write_text("brief\n")
    run(router.update(type_="project", id_="7", version=_read(router).version, file_path=str(src)))
    assert _read(router).meta["attachments"] == {"count": 1, "has_raw": True, "names": ["brief.txt"]}


def test_the_envelope_and_the_store_agree(tmp_path: Path) -> None:
    router, _ = _router(tmp_path)
    run(router.create(type_="artifact", id_="deck", parent="project/7", frontmatter={"title": "Deck"}))
    run(
        router.update(
            type_="artifact", id_="deck", version=_read(router, "artifact", "deck").version, frontmatter={"projection_status": "pending"}
        )
    )
    read = _read(router, "artifact", "deck")
    assert read.meta["projection"] == {"status": read.frontmatter["projection_status"]}


# --- the refusal ----------------------------------------------------------------------


def test_a_version_conflict_carries_the_current_entity_in_the_reads_shape(tmp_path: Path) -> None:
    router, _ = _router(tmp_path)
    stale = _read(router).version
    run(router.update(type_="project", id_="7", version=stale, frontmatter={"status": "moved-on"}))
    with pytest.raises(VersionConflictError) as exc:
        run(router.update(type_="project", id_="7", version=stale, frontmatter={"status": "mine"}))
    current = exc.value.details["current"]
    assert current["frontmatter"] == _read(router).frontmatter
    assert current["version"] == _read(router).version


# --- unchanged-attachments-pass ---------------------------------------------------------


def _with_attachment(tmp_path: Path) -> EntityRouter:
    router, _ = _router(tmp_path)
    src = tmp_path / "brief.txt"
    src.write_text("brief\n")
    run(router.update(type_="project", id_="7", version=_read(router).version, file_path=str(src)))
    return router


def test_a_different_attachments_list_is_refused(tmp_path: Path) -> None:
    router = _with_attachment(tmp_path)
    with pytest.raises(ServerOwnedKeyError, match="server_owned_key"):
        run(router.update(type_="project", id_="7", version=_read(router).version, frontmatter={"attachments": []}))
    assert _read(router).meta["attachments"]["names"] == ["brief.txt"]


def test_the_read_sent_back_with_one_field_changed_succeeds(tmp_path: Path) -> None:
    router = _with_attachment(tmp_path)
    read = _read(router)

    run(router.update(type_="project", id_="7", version=read.version, frontmatter={**read.frontmatter, "status": "active"}))

    after = _read(router)
    assert after.frontmatter["status"] == "active"
    assert after.meta["attachments"]["names"] == ["brief.txt"]


def test_the_read_sent_back_unchanged_changes_nothing(tmp_path: Path) -> None:
    router = _with_attachment(tmp_path)
    read = _read(router)
    events: list[object] = []
    bus = ChangeEventBus()
    bus.subscribe(events.append)
    router._events = bus

    result = run(router.update(type_="project", id_="7", version=read.version, frontmatter=dict(read.frontmatter), body=read.body))

    assert result.changed is False
    assert events == []
