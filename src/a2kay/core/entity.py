"""``Entity`` — the unit a2kay reads, validates and writes, however it arrived.

ADR 0036: an entity is ``type · id · parent · fields · body``, plus the ``meta`` the
server keeps about it. How it looks on disk — a markdown file, a frontmatter mapping, a
file name — is the file storage's business (``a2kay.services.files``), not this model's.

**Two strata, and only one of them is typed.** ``type``, ``id``, ``parent`` and ``meta``
are values a2kay constructs itself: a caller never supplies them raw. ``fields`` is the
author's data, title included, and stays an open mapping.

That asymmetry is the point. Reads must be TOTAL. One job file carrying
``timeout_seconds: "5m"`` once made every job in its directory undiscoverable, because
the read path raised on the one bad row and the caller was listing a folder. A model that
validated fields would put that failure back. Fields are coerced where they are USED
(``core/coerce.py``), never at the read edge; a ``created`` that does not parse becomes
``None`` in meta.

``title`` is a property, not an attribute: the title is a field, and an attribute would
be the same value stored twice with nothing keeping the copies equal.

**Server-owned values are not fields** (:data:`SERVER_OWNED`). The store stamps
``created``/``updated``, records attachments and projection state, and decides
type, id and parent; a write naming one of them as a field is refused.
"""

from __future__ import annotations

from datetime import UTC, date, datetime
from typing import TYPE_CHECKING, Annotated, Any, Literal, cast

from pydantic import BaseModel, ConfigDict, Field, PlainValidator, PrivateAttr, ValidationError, model_validator

from a2kay.core.document import Document
from a2kay.core.uri import EntityURI

if TYPE_CHECKING:
    from collections.abc import Mapping

#: An entity's fields as handed in, passed through pydantic untouched.
#:
#: Arbitrary author data — the ``dict[str, Any]`` looseness is the contract. The
#: :class:`~pydantic.PlainValidator` keeps whatever mapping arrived (a ruamel
#: ``CommentedMap`` included) instead of rebuilding it; nothing about the value is trusted
#: or checked, which is the point — see the module docstring on why reads stay total.
Fields = Annotated[dict[str, Any], PlainValidator(lambda v: v)]

#: Kept for the transition: the old name of :data:`Fields`.
Frontmatter = Fields

#: The keys the system owns. Never an entity's field; a store refuses a write naming one.
SERVER_OWNED: frozenset[str] = frozenset({"type", "id", "parent", "created", "updated", "attachments", "projection_status", "projection"})


class AttachmentEntry(BaseModel):
    """One stored attachment, as the entity records it.

    Declaration order is the key order the file storage writes. ``sha256`` is ``None``
    only for an entry written before hashes were recorded.
    """

    model_config = ConfigDict(frozen=True)

    name: str
    media_type: str
    size: int
    sha256: str | None = None
    role: str


class Projection(BaseModel):
    """An attachment-projecting entity's projection state (attachment-projection)."""

    model_config = ConfigDict(frozen=True)

    status: Literal["pending", "done", "failed"]
    engine: str | None = None
    fidelity: str | None = None
    reason: str | None = None
    lost: list[str] = []
    warnings: list[str] = []


class Meta(BaseModel):
    """What the server knows about an entity that is not the author's data."""

    model_config = ConfigDict(frozen=True)

    uri: str
    version: str
    created: datetime | None = None  # None when the stored value is absent or unreadable
    updated: datetime | None = None
    attachments: list[AttachmentEntry] = []
    projection: Projection | None = None


def parse_timestamp(value: Any) -> datetime | None:
    """A stored ``created``/``updated`` as a datetime, or ``None`` when it is not one."""
    if isinstance(value, datetime):
        return value if value.tzinfo is not None else value.replace(tzinfo=UTC)
    if isinstance(value, date):
        return datetime(value.year, value.month, value.day, tzinfo=UTC)
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = datetime.fromisoformat(value.strip())
    except ValueError:
        return None
    return parsed if parsed.tzinfo is not None else parsed.replace(tzinfo=UTC)


def format_timestamp(value: datetime) -> str:
    """The one spelling a2kay writes a timestamp in."""
    return value.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def attachment_entries(value: Any) -> list[AttachmentEntry]:
    """The well-formed entries of a stored ``attachments`` list; a malformed one is skipped."""
    out: list[AttachmentEntry] = []
    items: list[object] = list(cast("list[object]", value)) if isinstance(value, list) else []
    for item in items:
        try:
            out.append(AttachmentEntry.model_validate(item))
        except (ValidationError, TypeError, ValueError):
            continue
    return out


def projection_of(status: Any, block: Any) -> Projection | None:
    """Stored ``projection_status`` plus ``projection`` block as one value, or ``None``."""
    if status not in ("pending", "done", "failed"):
        return None
    detail: dict[str, Any] = dict(cast("dict[str, Any]", block)) if isinstance(block, dict) else {}
    known = {k: v for k, v in detail.items() if k in Projection.model_fields}
    try:
        return Projection.model_validate({**known, "status": status})
    except ValidationError:
        return Projection.model_validate({"status": status})


class Entity(BaseModel):
    """One entity, complete enough to validate and to hand back across a layer.

    Frozen, so a caller cannot edit what a store returned and expect the vault to
    agree. A write names what changes; it never mutates what it was given.
    """

    model_config = ConfigDict(frozen=True)

    type: str
    id: str = ""
    parent: EntityURI | None = None  # where it is placed; None for a top-level entity
    fields: Fields = Field(default_factory=dict)
    body: str = ""
    meta: Meta | None = None  # None only before the entity is written
    # Transitional (entity-is-fields-and-meta 6.4): the file location, until `locate`.
    path: str | None = None

    # Transitional: the stored mapping an entity was built from, so `frontmatter` can
    # return it unchanged (comments and key order included) while readers move to
    # `fields` and `meta`. Deleted with the compatibility properties.
    _source: dict[str, Any] | None = PrivateAttr(default=None)

    @model_validator(mode="before")
    @classmethod
    def _from_frontmatter(cls, data: Any) -> Any:
        """Transitional: accept the old ``frontmatter``/``uri``/``version`` keywords."""
        if not isinstance(data, dict) or not ({"frontmatter", "uri", "version"} & data.keys()):
            return data
        data = dict(cast("dict[str, Any]", data))
        fm = cast("Mapping[str, Any] | None", data.pop("frontmatter", None))
        uri = cast("str | None", data.pop("uri", None))
        version = cast("str | None", data.pop("version", None))
        source: Mapping[str, Any] = fm if fm is not None else {}
        if uri and not data.get("id"):
            data["id"] = uri.rsplit("/", 1)[-1]
        if fm is not None and "fields" not in data:
            data["fields"] = {k: v for k, v in fm.items() if k not in SERVER_OWNED}
        if version is not None and data.get("meta") is None:
            type_, id_ = str(data.get("type", "")), str(data.get("id", ""))
            data["meta"] = Meta(
                uri=uri or str(EntityURI(type=type_, id=id_)),
                version=version,
                created=parse_timestamp(source.get("created")),
                updated=parse_timestamp(source.get("updated")),
                attachments=attachment_entries(source.get("attachments")),
                projection=projection_of(source.get("projection_status"), source.get("projection")),
            )
        return data

    def __init__(self, **data: Any) -> None:
        source = data.get("frontmatter")
        super().__init__(**data)
        object.__setattr__(self, "_source", source)

    @classmethod
    def from_document(cls, type_: str, doc: Document, **fields: Any) -> Entity:
        """Transitional: the parsed file plus its type. Replaced by ``files.parse``."""
        return cls(type=type_, frontmatter=doc.frontmatter, body=doc.body, **fields)

    def to_document(self) -> Document:
        """Transitional: this entity as the parse-shaped document the write side takes."""
        return Document(frontmatter=self.frontmatter, body=self.body)

    @property
    def title(self) -> str | None:
        """The entity's title, read from its fields — never a second copy of it."""
        value = self.fields.get("title")
        return None if value is None else str(value)

    @property
    def ref(self) -> EntityURI:
        """This entity's ``(type, id)`` address, canonical per ADR 0032."""
        return EntityURI(type=self.type, id=self.id)

    # --- transitional compatibility (deleted in entity-is-fields-and-meta 6.4) --------

    @property
    def uri(self) -> str | None:
        return self.meta.uri if self.meta is not None else (str(self.ref) if self.id else None)

    @property
    def version(self) -> str | None:
        return self.meta.version if self.meta is not None else None

    @property
    def frontmatter(self) -> dict[str, Any]:
        if self._source is not None:
            return self._source
        return {**self.fields, **server_owned_frontmatter(self)}


def server_owned_frontmatter(entity: Entity) -> dict[str, Any]:
    """The server-owned keys an entity's file carries, as the wire still shows them.

    ``type`` always; ``created``/``updated`` when known; ``attachments`` when there are
    any; ``projection_status`` and ``projection`` for a projecting entity.
    """
    out: dict[str, Any] = {"type": entity.type}
    meta = entity.meta
    if meta is None:
        return out
    if meta.created is not None:
        out["created"] = format_timestamp(meta.created)
    if meta.updated is not None:
        out["updated"] = format_timestamp(meta.updated)
    if meta.attachments:
        out["attachments"] = [a.model_dump() for a in meta.attachments]
    if meta.projection is not None:
        out["projection_status"] = meta.projection.status
        detail = meta.projection.model_dump(exclude={"status"}, exclude_defaults=True)
        if detail:
            out["projection"] = detail
    return out


__all__ = [
    "SERVER_OWNED",
    "AttachmentEntry",
    "Entity",
    "Fields",
    "Frontmatter",
    "Meta",
    "Projection",
    "attachment_entries",
    "format_timestamp",
    "parse_timestamp",
    "projection_of",
    "server_owned_frontmatter",
]
