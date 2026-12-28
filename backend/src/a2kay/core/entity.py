from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from typing import Annotated, Literal, cast

from pydantic import BaseModel, ConfigDict, Field, PlainValidator, ValidationError

from a2kay.core.uri import EntityURI

Fields = Annotated[dict[str, object], PlainValidator(lambda v: v)]

SERVER_OWNED: frozenset[str] = frozenset({"type", "id", "parent", "created", "updated", "attachments", "aspects", "effective_trust"})


ProjectionStatus = Literal["pending", "done", "failed", "none"]


class AttachmentProjection(BaseModel):
    """The projection of one attachment: the Markdown mirror the server writes beside it (ADR 0054).

    ``file`` names the projection file in the same attachments folder (``{name}.md``) once it is
    written. ``engine`` and ``fidelity`` are the converter's; ``reason`` says why there is none.
    """

    model_config = ConfigDict(frozen=True)

    status: ProjectionStatus
    file: str | None = None
    engine: str | None = None
    fidelity: str | None = None
    reason: str | None = None
    lost: list[str] | None = None


class AttachmentEntry(BaseModel):
    """One stored attachment, as the entity records it.

    Declaration order is the key order the file storage writes. ``sha256`` is ``None``
    only for an entry written before hashes were recorded. ``projection`` is ``None`` for a
    text attachment, which reads as itself.
    """

    model_config = ConfigDict(frozen=True)

    name: str
    media_type: str
    size: int
    sha256: str | None = None
    role: str
    projection: AttachmentProjection | None = None

    def stored(self) -> dict[str, object]:
        return self.model_dump(exclude_none=True)


class Meta(BaseModel):
    """What the server knows about an entity that is not the author's data."""

    model_config = ConfigDict(frozen=True)

    uri: str
    version: str
    created: datetime | None = None
    updated: datetime | None = None
    attachments: list[AttachmentEntry] = []
    aspects: list[str] = []


def parse_timestamp(value: object) -> datetime | None:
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


def moved_stamp(previous: datetime | None) -> datetime:
    now = datetime.now(UTC).replace(microsecond=0)
    return now if previous is None or now > previous else previous.replace(microsecond=0) + timedelta(seconds=1)


def format_timestamp(value: datetime) -> str:
    return value.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def attachment_entries(value: object) -> list[AttachmentEntry]:
    out: list[AttachmentEntry] = []
    items: list[object] = list(cast("list[object]", value)) if isinstance(value, list) else []
    for item in items:
        try:
            out.append(AttachmentEntry.model_validate(item))
        except (ValidationError, TypeError, ValueError):
            bare = {k: v for k, v in cast("dict[str, object]", item).items() if k != "projection"} if isinstance(item, dict) else None
            try:
                out.append(AttachmentEntry.model_validate(bare))
            except (ValidationError, TypeError, ValueError):
                continue
    return out


class Entity(BaseModel):
    """One entity, complete enough to validate and to hand back across a layer.

    Frozen, so a caller cannot edit what a store returned and expect the vault to
    agree. A write names what changes; it never mutates what it was given. An unknown
    keyword is refused, so a caller still passing the old ``frontmatter=`` fails loudly
    instead of building an entity with no fields.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    type: str
    id: str = ""
    parent: EntityURI | None = None
    fields: Fields = Field(default_factory=dict)
    body: str = ""
    meta: Meta | None = None

    @property
    def title(self) -> str | None:
        value = self.fields.get("title")
        return None if value is None else str(value)

    @property
    def ref(self) -> EntityURI:
        return EntityURI(type=self.type, id=self.id)


def server_owned_frontmatter(entity: Entity) -> dict[str, object]:
    out: dict[str, object] = {"type": entity.type}
    meta = entity.meta
    if meta is None:
        return out
    if meta.created is not None:
        out["created"] = format_timestamp(meta.created)
    if meta.updated is not None:
        out["updated"] = format_timestamp(meta.updated)
    if meta.attachments:
        out["attachments"] = [a.stored() for a in meta.attachments]
    if meta.aspects:
        out["aspects"] = list(meta.aspects)
    return out


__all__ = [
    "SERVER_OWNED",
    "AttachmentEntry",
    "AttachmentProjection",
    "Entity",
    "Fields",
    "Meta",
    "ProjectionStatus",
    "attachment_entries",
    "format_timestamp",
    "parse_timestamp",
    "server_owned_frontmatter",
]
