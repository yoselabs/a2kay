"""The wire speaks fields and meta, never storage (entity-is-fields-and-meta D9; mcp-wire-v2).

`entity.create`/`update` take `title` and `fields`; `read` returns `title`, `fields` and a typed
`meta`. A server-owned key inside `fields` is refused, never silently dropped, and nothing
on the wire names a path, a slug or a frontmatter mapping. The refusals of the arguments are
rows of `tests/routers/entity/test_entity_args.py`; what a write and a read carry is pinned here.
"""

from __future__ import annotations

import hashlib
from typing import TYPE_CHECKING

import pytest

from a2kay.core import version as version_
from a2kay.core.entity import SERVER_OWNED
from a2kay.core.events import ChangeEventBus
from a2kay.core.files import frontmatter_io
from a2kay.core.typed_errors import VersionConflictError
from a2kay.routers.entity import EntityRouter
from a2kay.services.validation import ValidationService
from a2kay.wire.models import Attach, EntityRead, ProjectionInfo
from tests._helpers import as_map, as_sent, as_str, decider, dig, run
from tests.conftest import build_vault

if TYPE_CHECKING:
    from pathlib import Path


ACME = "Projects/007-acme/README.md"


def _router(tmp_path: Path) -> tuple[EntityRouter, Path]:
    v = build_vault(tmp_path)
    validation = ValidationService(schemas=v.ontology, ref_resolver=v.graph)
    router = EntityRouter(vault_root=v.layout.vault_root, ontology=v.ontology, validation=validation, graph=v.graph, instance="t")
    run(router.create(type_="project", id_="7", title="Acme", body="Notes.\n"))
    return router, v.layout.vault_root


def _read(router: EntityRouter, ref: str = "project/7") -> EntityRead:
    return run(router.read(ref=ref))


# --- in -----------------------------------------------------------------------------


@pytest.mark.parametrize("argument", ["slug", "args", "frontmatter", "path", "file_path"])
def test_create_takes_no_storage_arguments(tmp_path: Path, argument: str) -> None:
    router, _ = _router(tmp_path)
    extra: dict[str, object] = {argument: "x"}
    with pytest.raises(TypeError):
        run(as_sent(router.create, type_="decision", fields=decider(router), parent="project/7", title="X", **extra))


# --- out ----------------------------------------------------------------------------


def test_fields_carry_no_title_and_no_server_owned_key(tmp_path: Path) -> None:
    router, _ = _router(tmp_path)
    run(router.create(type_="doc", id_="deck", parent="project/7", title="Deck"))
    read = _read(router, "doc/deck")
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
    created = run(router.create(type_="project", id_="9", title="Contoso", body="Notes.\n"))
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


def test_the_envelope_carries_nothing_extra_when_nothing_else_applies(tmp_path: Path) -> None:
    router, _ = _router(tmp_path)
    meta = _read(router).meta
    assert meta.attachments == []
    assert meta.truncated is None
    assert set(meta.model_dump(mode="json")) == {"created", "updated", "version", "attachments"}


# --- what the ref already says (a2kay-rded) -----------------------------------------------


def test_a_read_leaves_out_the_kind_and_id_its_ref_says_and_reads_back_whole(tmp_path: Path) -> None:
    router, _ = _router(tmp_path)
    read = _read(router)
    dumped = read.model_dump(mode="json")
    assert dumped["ref"] == "project/7"
    assert not {"type", "id"} & set(dumped)
    again = EntityRead.model_validate(dumped)
    assert (again.type, again.id) == ("project", "7")
    assert again == read


def test_the_envelope_lists_attachments(tmp_path: Path) -> None:
    router, _ = _router(tmp_path)
    src = tmp_path / "brief.txt"
    src.write_text("brief\n")
    run(router.update(ref="project/7", version=_read(router).meta.version, attach=Attach(local_file=str(src))))
    atts = _read(router).meta.attachments
    assert [(a.name, a.size, a.role) for a in atts] == [("brief.txt", 6, "supporting")]


def test_the_envelope_and_the_store_agree_on_an_attachments_projection(tmp_path: Path) -> None:
    router, vault = _router(tmp_path)
    src = tmp_path / "brief.html"
    src.write_text("<p>brief</p>\n")
    run(router.update(ref="project/7", version=_read(router).meta.version, attach=Attach(local_file=str(src))))
    (att,) = _read(router).meta.attachments
    assert att.projection == ProjectionInfo(status="pending")
    stored = frontmatter_io.read(vault / ACME).frontmatter
    assert dig(stored, "attachments", 0, "projection") == {"status": "pending"}
    assert "projection" not in _read(router).fields


# --- the refusal ----------------------------------------------------------------------


def test_a_version_conflict_carries_the_current_entity_without_its_body(tmp_path: Path) -> None:
    router, _ = _router(tmp_path)
    stale = _read(router).meta.version
    run(router.update(ref="project/7", version=stale, fields={"status": "moved-on"}))
    with pytest.raises(VersionConflictError) as exc:
        run(router.update(ref="project/7", version=stale, fields={"status": "mine"}))
    current = as_map(exc.value.details["current"])
    now = _read(router).model_dump(mode="json")
    assert "body" not in current
    assert current["body_sha256"] == hashlib.sha256((now["body"] or "").encode()).hexdigest()
    assert {k: v for k, v in current.items() if k != "body_sha256"} == {k: v for k, v in now.items() if k != "body"}
    assert dig(current, "meta", "version") == _read(router).meta.version


def test_a_version_sent_as_a_part_token_without_its_suffix_is_named(tmp_path: Path) -> None:
    router, _ = _router(tmp_path)
    token = version_.partial(_read(router).meta.version)
    with pytest.raises(VersionConflictError) as exc:
        run(router.update(ref="project/7", version=token.removesuffix("~part"), fields={"status": "mine"}))
    assert "~part" in as_str(exc.value.details["note"])
    assert "~part" in (exc.value.hint or "")


# --- unchanged-attachments-pass ---------------------------------------------------------


def _with_attachment(tmp_path: Path) -> EntityRouter:
    router, _ = _router(tmp_path)
    src = tmp_path / "brief.txt"
    src.write_text("brief\n")
    run(router.update(ref="project/7", version=_read(router).meta.version, attach=Attach(local_file=str(src))))
    return router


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
