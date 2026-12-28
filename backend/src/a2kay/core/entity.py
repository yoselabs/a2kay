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
(``core/schema/coerce.py``), never at the read edge; a ``created`` that does not parse becomes
``None`` in meta.

``title`` is a property, not an attribute: the title is a field, and an attribute would
be the same value stored twice with nothing keeping the copies equal.

**Server-owned values are not fields** (:data:`SERVER_OWNED`). The store stamps
``created``/``updated``, records attachments and their projections, and decides
type, id and parent; a write naming one of them as a field is refused.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from typing import Annotated, Literal, cast

from pydantic import BaseModel, ConfigDict, Field, PlainValidator, ValidationError

from a2kay.core.uri import EntityURI

#: An entity's fields as handed in, passed through pydantic untouched.
#:
#: Arbitrary author data — the ``dict[str, object]`` looseness is the contract. The
#: :class:`~pydantic.PlainValidator` keeps whatever mapping arrived (a ruamel
#: ``CommentedMap`` included) instead of rebuilding it; nothing about the value is trusted
#: or checked, which is the point — see the module docstring on why reads stay total.
Fields = Annotated[dict[str, object], PlainValidator(lambda v: v)]

#: The keys the system owns. Never an entity's field; a store refuses a write naming one.
SERVER_OWNED: frozenset[str] = frozenset({"type", "id", "parent", "created", "updated", "attachments", "aspects", "effective_trust"})


#: Where an attachment's projection stands: waiting for the job, written, the converter
#: gave up, or no converter reads this kind of file.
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
        """The entry as the manifest holds it: no key for a value that is absent."""
        return self.model_dump(exclude_none=True)


class Meta(BaseModel):
    """What the server knows about an entity that is not the author's data."""

    model_config = ConfigDict(frozen=True)

    uri: str
    version: str
    created: datetime | None = None  # None when the stored value is absent or unreadable
    updated: datetime | None = None
    attachments: list[AttachmentEntry] = []
    #: The aspects the entity's fields attach (``crm.contact``): kept by the server on every write.
    aspects: list[str] = []


def parse_timestamp(value: object) -> datetime | None:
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


def moved_stamp(previous: datetime | None) -> datetime:
    """The ``updated`` a move writes: now, or a second past ``previous`` when now would spell
    the same second. A stamp is written to the second, and a move within the second of the
    last write would otherwise keep the version, letting a stale writer pass its check."""
    now = datetime.now(UTC).replace(microsecond=0)
    return now if previous is None or now > previous else previous.replace(microsecond=0) + timedelta(seconds=1)


def format_timestamp(value: datetime) -> str:
    """The one spelling a2kay writes a timestamp in."""
    return value.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def attachment_entries(value: object) -> list[AttachmentEntry]:
    """The well-formed entries of a stored ``attachments`` list; a malformed one is skipped."""
    out: list[AttachmentEntry] = []
    items: list[object] = list(cast("list[object]", value)) if isinstance(value, list) else []
    for item in items:
        try:
            out.append(AttachmentEntry.model_validate(item))
        except (ValidationError, TypeError, ValueError):
            # A projection block nobody can read leaves the file it describes listed.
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
    parent: EntityURI | None = None  # where it is placed; None for a top-level entity
    fields: Fields = Field(default_factory=dict)
    body: str = ""
    meta: Meta | None = None  # None only before the entity is written

    @property
    def title(self) -> str | None:
        """The entity's title, read from its fields — never a second copy of it."""
        value = self.fields.get("title")
        return None if value is None else str(value)

    @property
    def ref(self) -> EntityURI:
        """This entity's ``(type, id)`` address, canonical per ADR 0032."""
        return EntityURI(type=self.type, id=self.id)


def server_owned_frontmatter(entity: Entity) -> dict[str, object]:
    """The server-owned keys an entity's file carries, as the wire still shows them.

    ``type`` always; ``created``/``updated`` when known; ``attachments`` when there are
    any; ``aspects`` when it attaches any.
    """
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
