"""The domain entity: type, id, parent, fields, body and a typed meta (entity-is-fields-and-meta)."""

from __future__ import annotations

from datetime import UTC, datetime

from a2kay.core.document import Document
from a2kay.core.entity import SERVER_OWNED, AttachmentEntry, Entity, Meta, Projection, parse_timestamp
from a2kay.core.uri import EntityURI
from a2kay.core.version import compute_version, version_of


def _meta(**over: object) -> Meta:
    return Meta.model_validate({"uri": "kay://entity/decision/7", "version": "v1", "created": None, "updated": None, **over})


def test_an_entity_is_type_id_parent_fields_body_meta() -> None:
    parent = EntityURI(type="project", id="85")
    entity = Entity(type="decision", id="7", parent=parent, fields={"title": "Pick DuckDB", "status": "open"}, body="b\n", meta=_meta())

    assert entity.parent == parent
    assert entity.fields == {"title": "Pick DuckDB", "status": "open"}
    assert entity.title == "Pick DuckDB"
    assert entity.meta is not None
    assert entity.meta.uri == "kay://entity/decision/7"


def test_title_reads_the_title_field() -> None:
    assert Entity(type="note", id="n", fields={}).title is None
    assert Entity(type="note", id="n", fields={"title": 3}).title == "3"


def test_meta_and_projection_round_trip() -> None:
    meta = _meta(
        created=datetime(2026, 1, 2, 3, 4, 5, tzinfo=UTC),
        attachments=[{"name": "a.pdf", "media_type": "application/pdf", "size": 3, "sha256": "x", "role": "source"}],
        projection={"status": "done", "engine": "markitdown", "fidelity": "high", "lost": ["tables"]},
    )

    again = Meta.model_validate(meta.model_dump())

    assert again == meta
    assert again.attachments == [AttachmentEntry(name="a.pdf", media_type="application/pdf", size=3, sha256="x", role="source")]
    assert again.projection == Projection(status="done", engine="markitdown", fidelity="high", lost=["tables"])


def test_a_timestamp_that_does_not_parse_is_none() -> None:
    assert parse_timestamp("not a date") is None
    assert parse_timestamp(None) is None
    assert parse_timestamp("2026-01-02T03:04:05Z") == datetime(2026, 1, 2, 3, 4, 5, tzinfo=UTC)
    assert parse_timestamp(datetime(2026, 1, 2, tzinfo=UTC)) == datetime(2026, 1, 2, tzinfo=UTC)


def test_server_owned_names_nine_keys() -> None:
    assert {"type", "id", "parent", "created", "updated", "attachments", "projection_status", "projection", "aspects"} == SERVER_OWNED


def test_a_version_over_fields_and_body_equals_the_document_version() -> None:
    fm = {"title": "X", "status": "open"}

    assert version_of(fm, "body\n") == compute_version(Document(frontmatter=fm, body="body\n"))
