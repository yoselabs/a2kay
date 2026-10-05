"""The wire speaks fields and meta, never storage (entity-is-fields-and-meta D9; mcp-wire-v2).

`entity.create`/`update` take `title`, `fields` and the server-owned arguments that exist
(`created` on create, `projection` on update); `read` returns `title`, `fields` and a typed
`meta`. A server-owned key inside `fields` is refused, never silently dropped, and nothing
on the wire names a path, a slug or a frontmatter mapping. Each rule is pinned here.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import pytest

from a2kay.core import frontmatter_io
from a2kay.core.entity import SERVER_OWNED
from a2kay.core.events import ChangeEventBus
from a2kay.core.typed_errors import ServerOwnedKeyError, VersionConflictError
from a2kay.routers.entity import EntityRouter
from a2kay.services.validation import ValidationService
from a2kay.wire.models import Attach, ProjectionInfo
from tests._helpers import run
from tests.conftest import build_vault

if TYPE_CHECKING:
    from pathlib import Path

    from a2kay.wire.models import EntityRead

ACME = "Projects/007-acme/README.md"


def _router(tmp_path: Path) -> tuple[EntityRouter, Path]:
    v = build_vault(tmp_path)
    validation = ValidationService(schemas=v.ontology, ref_resolver=v.graph)
    router = EntityRouter(vault_root=v.layout.vault_root, ontology=v.ontology, validation=validation, graph=v.graph, instance="t")
    run(router.create(type_="project", id_="7", title="Acme"))
    return router, v.layout.vault_root


def _read(router: EntityRouter, ref: str = "project/7") -> EntityRead:
    return run(router.read(ref=ref))


# --- in -----------------------------------------------------------------------------


@pytest.mark.parametrize("key", sorted(SERVER_OWNED))
def test_a_server_owned_key_in_create_fields_is_refused(tmp_path: Path, key: str) -> None:
    router, vault = _router(tmp_path)
    with pytest.raises(ServerOwnedKeyError, match="server_owned_key") as exc:
        run(router.create(type_="project", id_="8", title="Fabrikam", fields={key: "x"}))
    assert exc.value.details["keys"] == [key]
    assert not (vault / "Projects" / "008-fabrikam").exists()


def test_created_seeds_created_and_updated_is_now(tmp_path: Path) -> None:
    router, _ = _router(tmp_path)
    run(router.create(type_="project", id_="8", title="Fabrikam", created="2024-05-06T07:08:09Z"))
    read = _read(router, "project/8")
    assert (read.type, read.id) == ("project", "8")
    assert read.meta.created == "2024-05-06T07:08:09Z"
    assert read.meta.updated is not None
    assert read.meta.updated != "2024-05-06T07:08:09Z"


def test_projection_is_set_as_projection_state(tmp_path: Path) -> None:
    router, _ = _router(tmp_path)
    run(router.create(type_="artifact", id_="deck", parent="project/7", title="Deck"))
    run(
        router.update(
            ref="artifact/deck",
            version=_read(router, "artifact/deck").meta.version,
            projection={"status": "done", "engine": "markitdown", "fidelity": "high"},
        )
    )
    read = _read(router, "artifact/deck")
    assert read.meta.projection == ProjectionInfo(status="done", engine="markitdown", fidelity="high")
    assert "projection_status" not in read.fields
    assert "projection" not in read.fields


def test_a_parent_in_update_fields_is_refused(tmp_path: Path) -> None:
    router, _ = _router(tmp_path)
    with pytest.raises(ServerOwnedKeyError, match="server_owned_key"):
        run(router.update(ref="project/7", version=_read(router).meta.version, fields={"parent": "project/8"}))


def test_a_created_in_update_fields_is_refused_and_created_is_kept(tmp_path: Path) -> None:
    router, _ = _router(tmp_path)
    before = _read(router).meta.created
    with pytest.raises(ServerOwnedKeyError, match="server_owned_key"):
        run(router.update(ref="project/7", version=_read(router).meta.version, fields={"created": "2001-01-01T00:00:00Z", "status": "x"}))
    after = _read(router)
    assert after.meta.created == before
    assert after.fields["status"] != "x"


def test_an_id_names_a_slug_named_kind(tmp_path: Path) -> None:
    router, _ = _router(tmp_path)
    created = run(router.create(type_="artifact", id_="deck", parent="project/7", title="Pitch deck"))
    assert created.ref == "artifact/deck"


@pytest.mark.parametrize("argument", ["slug", "args", "frontmatter", "path", "file_path"])
def test_create_takes_no_storage_arguments(tmp_path: Path, argument: str) -> None:
    router, _ = _router(tmp_path)
    extra: dict[str, Any] = {argument: "x"}
    with pytest.raises(TypeError):
        run(router.create(type_="decision", parent="project/7", title="X", **extra))


# --- out ----------------------------------------------------------------------------


def test_fields_carry_no_title_and_no_server_owned_key(tmp_path: Path) -> None:
    router, _ = _router(tmp_path)
    run(router.create(type_="artifact", id_="deck", parent="project/7", title="Deck"))
    read = _read(router, "artifact/deck")
    assert not (set(read.fields) & (SERVER_OWNED | {"title"}))
    assert (read.title, read.id) == ("Deck", "deck")
    assert read.meta.created is not None
    assert read.meta.updated is not None


def test_an_unreadable_timestamp_is_absent(tmp_path: Path) -> None:
    router, vault = _router(tmp_path)
    path = vault / ACME
    doc = frontmatter_io.read(path)
    frontmatter_io.write(path, doc.with_frontmatter({**doc.frontmatter, "created": "last spring"}))
    assert _read(router).meta.created is None


def test_a_numbered_kinds_name_comes_from_the_title(tmp_path: Path) -> None:
    router, vault = _router(tmp_path)
    created = run(router.create(type_="project", id_="9", title="Contoso"))
    assert created.ref == "project/9"
    assert (vault / "Projects" / "009-contoso" / "README.md").is_file()


def test_an_empty_attachments_list_reads_as_empty(tmp_path: Path) -> None:
    router, vault = _router(tmp_path)
    path = vault / ACME
    doc = frontmatter_io.read(path)
    frontmatter_io.write(path, doc.with_frontmatter({**doc.frontmatter, "attachments": []}))
    assert _read(router).meta.attachments == []


def test_a_read_names_no_storage(tmp_path: Path) -> None:
    router, _ = _router(tmp_path)
    dumped = _read(router).model_dump(mode="json")
    assert dumped["ref"] == "project/7"
    for gone in ("path", "frontmatter", "uri", "parent", "backlinks", "outgoing", "version"):
        assert gone not in dumped
    assert "kay://" not in _read(router).model_dump_json()


# --- the meta envelope (read-enrichers, replaced) -------------------------------------


def test_the_envelope_carries_only_defaults_when_nothing_else_applies(tmp_path: Path) -> None:
    router, _ = _router(tmp_path)
    meta = _read(router).meta
    assert meta.defaulted == ["status", "horizon"]
    assert meta.attachments == []
    assert meta.projection is None
    assert meta.truncated is None


def test_the_envelope_lists_attachments(tmp_path: Path) -> None:
    router, _ = _router(tmp_path)
    src = tmp_path / "brief.txt"
    src.write_text("brief\n")
    run(router.update(ref="project/7", version=_read(router).meta.version, attach=Attach(local_file=str(src))))
    atts = _read(router).meta.attachments
    assert [(a.name, a.size, a.role) for a in atts] == [("brief.txt", 6, "supporting")]


def test_the_envelope_and_the_store_agree(tmp_path: Path) -> None:
    router, vault = _router(tmp_path)
    run(router.create(type_="artifact", id_="deck", parent="project/7", title="Deck"))
    run(router.update(ref="artifact/deck", version=_read(router, "artifact/deck").meta.version, projection={"status": "pending"}))
    read = _read(router, "artifact/deck")
    assert read.meta.projection == ProjectionInfo(status="pending")
    stored = frontmatter_io.read(vault / "Projects" / "007-acme" / "artifacts" / "deck.md").frontmatter
    assert stored["projection_status"] == "pending"


# --- the refusal ----------------------------------------------------------------------


def test_a_version_conflict_carries_the_current_entity_in_the_reads_shape(tmp_path: Path) -> None:
    router, _ = _router(tmp_path)
    stale = _read(router).meta.version
    run(router.update(ref="project/7", version=stale, fields={"status": "moved-on"}))
    with pytest.raises(VersionConflictError) as exc:
        run(router.update(ref="project/7", version=stale, fields={"status": "mine"}))
    current = exc.value.details["current"]
    assert current == _read(router).model_dump(mode="json")
    assert current["meta"]["version"] == _read(router).meta.version


# --- unchanged-attachments-pass ---------------------------------------------------------


def _with_attachment(tmp_path: Path) -> EntityRouter:
    router, _ = _router(tmp_path)
    src = tmp_path / "brief.txt"
    src.write_text("brief\n")
    run(router.update(ref="project/7", version=_read(router).meta.version, attach=Attach(local_file=str(src))))
    return router


def test_an_attachments_list_in_fields_is_refused(tmp_path: Path) -> None:
    router = _with_attachment(tmp_path)
    with pytest.raises(ServerOwnedKeyError, match="server_owned_key"):
        run(router.update(ref="project/7", version=_read(router).meta.version, fields={"attachments": []}))
    assert [a.name for a in _read(router).meta.attachments] == ["brief.txt"]


def test_the_read_sent_back_with_one_field_changed_succeeds(tmp_path: Path) -> None:
    router = _with_attachment(tmp_path)
    read = _read(router)

    run(router.update(ref="project/7", version=read.meta.version, title=read.title, fields={**read.fields, "status": "active"}))

    after = _read(router)
    assert after.fields["status"] == "active"
    assert [a.name for a in after.meta.attachments] == ["brief.txt"]


def test_the_read_sent_back_unchanged_changes_nothing(tmp_path: Path) -> None:
    router = _with_attachment(tmp_path)
    read = _read(router)
    events: list[object] = []
    bus = ChangeEventBus()
    bus.subscribe(events.append)
    router._events = bus

    result = run(router.update(ref="project/7", version=read.meta.version, title=read.title, fields=dict(read.fields), body=read.body))

    assert result.changed is False
    assert events == []
