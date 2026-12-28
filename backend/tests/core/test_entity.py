"""The domain entity: type, id, parent, fields, body and a typed meta (entity-is-fields-and-meta)."""

from __future__ import annotations

from datetime import UTC, datetime

from a2kay.core.entity import SERVER_OWNED, AttachmentEntry, AttachmentProjection, Entity, Meta, attachment_entries, parse_timestamp
from a2kay.core.files.document import Document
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


def test_meta_and_an_attachments_projection_round_trip() -> None:
    projection = {"status": "done", "file": "a.pdf.md", "engine": "pymupdf4llm", "fidelity": "high"}
    meta = _meta(
        created=datetime(2026, 1, 2, 3, 4, 5, tzinfo=UTC),
        attachments=[
            {"name": "a.pdf", "media_type": "application/pdf", "size": 3, "sha256": "x", "role": "source", "projection": projection}
        ],
    )

    again = Meta.model_validate(meta.model_dump())

    assert again == meta
    assert again.attachments[0].projection == AttachmentProjection(status="done", file="a.pdf.md", engine="pymupdf4llm", fidelity="high")


def test_an_entry_is_stored_without_the_keys_it_has_no_value_for() -> None:
    entry = AttachmentEntry(name="a.md", media_type="text/markdown", size=3, sha256="x", role="supporting")
    assert entry.stored() == {"name": "a.md", "media_type": "text/markdown", "size": 3, "sha256": "x", "role": "supporting"}


def test_an_unreadable_projection_leaves_its_attachment_listed() -> None:
    entries = attachment_entries([{"name": "a.pdf", "media_type": "application/pdf", "size": 3, "role": "source", "projection": "done"}])
    assert entries == [AttachmentEntry(name="a.pdf", media_type="application/pdf", size=3, role="source")]


def test_a_timestamp_that_does_not_parse_is_none() -> None:
    assert parse_timestamp("not a date") is None
    assert parse_timestamp(None) is None
    assert parse_timestamp("2026-01-02T03:04:05Z") == datetime(2026, 1, 2, 3, 4, 5, tzinfo=UTC)
    assert parse_timestamp(datetime(2026, 1, 2, tzinfo=UTC)) == datetime(2026, 1, 2, tzinfo=UTC)


def test_server_owned_names_eight_keys() -> None:
    assert {"type", "id", "parent", "created", "updated", "attachments", "aspects", "effective_trust"} == SERVER_OWNED


def test_a_version_over_fields_and_body_equals_the_document_version() -> None:
    fm: dict[str, object] = {"title": "X", "status": "open"}

    assert version_of(fm, "body\n") == compute_version(Document(frontmatter=fm, body="body\n"))
