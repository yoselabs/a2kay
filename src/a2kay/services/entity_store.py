"""``EntityStore`` — the interface every entity storage satisfies.

The vault's ``.md`` file is the only complete copy of an entity. ``graph.sqlite`` is a
partial projection of its frontmatter and ``search.sqlite`` a lossy chunk index; neither
can reconstruct one. So reads split by cost, and this is the half that opens the
document: every read of an entity's content, and every write of any kind.

**What it owns.** Every ``Path``. Pattern resolution, template loading, composition,
atomic writes, the version precondition, the keyed merge of inline items, id minting,
the server-owned values (stamps, attachments, projection), attachment bytes,
container-vs-leaf relocation, and the index refresh that follows a write. The interface
speaks addresses, fields and meta (entity-is-fields-and-meta D6): no path, slug or
pattern placeholder crosses it, except the transitional :meth:`EntityStore.locate`.

**What a write looks like.** A caller names the keys it is changing — ``set``, ``unset``,
``body`` — and never assembles a frontmatter mapping. That is not convenience:
``Document.with_frontmatter`` deletes every key it is not handed, along with the comments
attached to them, and four call sites used to have to remember it. Under a patch
interface there is no caller that could forget.

**What crosses out.** An ``Entity`` — ``type · id · parent · fields · body · meta`` —
never a ``Document``. Comments and key order are the file's, and stay in the file store,
which rewrites only the keys a write names.

**Two adapters, one interface.** :class:`~a2kay.services.files.store.VaultEntityStore`
over the filesystem — the file storage, which alone knows how an entity looks on disk
(ADR 0036) — and :class:`~a2kay.services.entity_store_memory.MemoryEntityStore` for
tests, which is what lets a test about cardinality stop writing markdown.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Protocol

from pydantic import BaseModel, ConfigDict

from a2kay.core.entity import SERVER_OWNED, AttachmentEntry, Entity, Projection
from a2kay.core.typed_errors import DuplicateValueError, LinkTargetKindError, ServerOwnedKeyError, ValidationFailedError

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable, Mapping, Sequence
    from contextlib import AbstractAsyncContextManager
    from datetime import datetime

    from a2kay.core.schema import EntityType
    from a2kay.core.uri import EntityURI
    from a2kay.services.validation import ValidationResult


def refuse_blocked(result: ValidationResult) -> None:
    """Refuse a write whose validation returned ``block`` (validation-service).

    ``validation_failed`` with every blocking finding, so the caller fixes them in one
    go; ``link_target_kind`` instead when every one is a link to a kind its field does
    not take. A domain invariant, so both stores call it.
    """
    if not result.is_block:
        return
    blocking = list(result.errors)
    if blocking and all(f.check == "link_target" and f.facts is not None for f in blocking):
        first = blocking[0]
        msg = f"link_target_kind: {first.reason}"
        raise LinkTargetKindError(msg, details={"field": first.field, **(first.facts or {})})
    # A finding's facts ride beside it — the form a field takes, the values it allows, the
    # entities a link may have meant — so the caller corrects the write from the refusal.
    findings = [{"check": f.check, "field": f.field, "reason": f.reason, **(f.facts or {})} for f in blocking]
    msg = "validation_failed: " + "; ".join(f"{f.check}:{f.reason}" for f in blocking) if blocking else "validation_failed"
    raise ValidationFailedError(msg, details={"findings": findings})


def refuse_server_owned(keys: Iterable[str]) -> None:
    """Refuse a field write that names a server-owned key (entity-is-fields-and-meta D2).

    A domain invariant, so both stores call it.
    """
    owned = sorted(set(keys) & SERVER_OWNED)
    if owned:
        msg = f"server_owned_key: {owned} are written by the server, never as fields"
        raise ServerOwnedKeyError(msg, details={"keys": owned})


def duplicate_value(schema: EntityType, fields: Mapping[str, Any], held: Callable[[str, str], Iterable[str]], ref: EntityURI) -> None:
    """Refuse a value another entity of the kind already holds in a ``unique`` field.

    ``held(field, value)`` names the entities that hold it; the store answers from
    wherever it keeps them. A domain invariant, so both stores call it.
    """
    for name in schema.unique:
        value = fields.get(name)
        if value is None or (isinstance(value, str) and not value.strip()):
            continue
        others = [uri for uri in held(name, str(value)) if uri != str(ref)]
        if others:
            msg = f"duplicate_value: {others[0]} already has {name} {value!r}"
            raise DuplicateValueError(
                msg,
                hint=f"link {others[0]} instead of creating a second {schema.name}",
                details={"field": name, "existing": others[0]},
            )


def item_keys(schema: EntityType) -> dict[str, str]:
    """``{field: key}`` for every ``list[<inline kind>]`` field — what ``save`` merges by key."""
    return {f.name: f.item_key for f in schema.fields if f.item_key is not None}


class SaveOutcome(BaseModel):
    """The result of a write, and whether it was one.

    ``changed`` is not decoration. An agent re-sending content it already sent is
    ordinary, and without this flag it is indistinguishable from a real edit: the file is
    rewritten, the indexes re-derived, a ``ChangeEvent`` published, and a job trigger can
    re-fire on its own unchanged output.
    """

    model_config = ConfigDict(frozen=True)

    entity: Entity
    changed: bool


class CreateOutcome(BaseModel):
    """The created entity and every companion the create emitted with it."""

    model_config = ConfigDict(frozen=True)

    entity: Entity
    companions: list[Entity] = []


class MoveOutcome(BaseModel):
    model_config = ConfigDict(frozen=True)

    entity: Entity


class OverlayOutcome(BaseModel):
    """A derived sibling written beside an entity. ``location`` is transitional, as
    :meth:`EntityStore.locate` is."""

    model_config = ConfigDict(frozen=True)

    version: str
    location: str


class AttachmentRef(BaseModel):
    """One located attachment, without its bytes — what a resource_link is built from."""

    model_config = ConfigDict(frozen=True)

    name: str
    media_type: str | None
    uri: str
    filename: str
    size: int


class AttachmentBytes(AttachmentRef):
    """The same, with the bytes. A separate type rather than an optional ``data`` field:
    a caller that asked for bytes always gets them, and one that asked for a link has no
    ``None`` to check. One notion of absence per value (AGENTS.md §2)."""

    data: bytes


class EntityStore(Protocol):
    """Document reads and every write, behind one surface."""

    def get(self, ref: EntityURI) -> Entity:
        """The entity at ``ref``, document opened. Raises ``NotFoundError``."""
        ...

    def exists(self, ref: EntityURI) -> bool: ...

    def create(
        self,
        type_: str,
        *,
        id_: str | None = None,
        parent: EntityURI | None = None,
        fields: Mapping[str, Any] = {},
        body: str | None = None,
        created: datetime | None = None,
    ) -> CreateOutcome:
        """Create an entity of ``type_``.

        ``id_`` absent: a numbered kind mints one; a slug-named kind takes the slug of
        ``fields["title"]``; with neither, ``id_required``. ``created`` seeds the creation
        time (migration provenance); the store stamps it otherwise.
        """
        ...

    def save(
        self,
        ref: EntityURI,
        *,
        set: Mapping[str, Any] = {},  # noqa: A002
        unset: Sequence[str] = (),
        body: str | None = None,
        if_version: str | None = None,
        force: bool = False,
        anchored: Mapping[str, Any] = {},
    ) -> SaveOutcome:
        """Patch an entity's fields and body.

        ``anchored`` holds link fields the caller did not send, re-written in anchored form
        (links-as-values D7a). They are written only when ``set``/``unset``/``body`` change
        something: anchoring alone never makes a write.
        """
        ...

    def restamp(self, ref: EntityURI, *, created: datetime | None = None, updated: datetime | None = None) -> Entity:
        """Set the stamps given and nothing else — migration tooling only (content-homes D2).

        ``created`` is refused as a field on every verb; this is how a migration restores
        the original one, and puts back an ``updated`` that its own maintenance write moved.
        No validation runs: the content did not change. No verb calls it and no surface
        lists it. Runs inside the caller's write scope like any write.
        """
        ...

    def set_projection(self, ref: EntityURI, projection: Projection) -> SaveOutcome:
        """Record projection state — meta, so never a field write (attachment-projection)."""
        ...

    def record_attachments(self, ref: EntityURI, entries: Sequence[AttachmentEntry]) -> SaveOutcome:
        """Replace the attachment manifest — what a hash backfill writes. Bytes do not move."""
        ...

    def move(self, ref: EntityURI, *, parent: EntityURI | None, if_version: str | None = None, force: bool = False) -> MoveOutcome: ...

    def remove(self, ref: EntityURI, *, if_version: str | None = None, force: bool = False) -> None: ...

    def write_overlay(self, ref: EntityURI, *, suffix: str, fields: Mapping[str, Any] = {}, body: str = "") -> OverlayOutcome: ...

    def attach(
        self,
        ref: EntityURI,
        *,
        file_path: str | None = None,
        data: bytes | None = None,
        name: str | None = None,
        media_type: str | None = None,
        role: str = "supporting",
    ) -> AttachmentEntry: ...

    def read_attachment(self, ref: EntityURI, name: str | None, *, limit: int = ...) -> AttachmentBytes:
        """One attachment's bytes, refused over ``limit`` (the wire ceiling by default)."""
        ...

    def describe_attachment(self, ref: EntityURI, name: str | None) -> AttachmentRef: ...

    def locate(self, ref: EntityURI) -> str:
        """Where the entity is stored, vault-relative — for operators (``admin locate``) only.

        The one path on this interface; no agent-facing result carries it. The memory store
        answers with the location the entity would have.
        """
        ...

    def write(self) -> AbstractAsyncContextManager[None]:
        """One mutating critical section.

        The write scope (server-owned-history D1): the scope is the verb, not
        the call: a ``create`` composes, writes, stores an attachment, emits companions
        and re-indexes, and per-call locking would let another writer land between any
        two of those.
        """
        ...


__all__ = [
    "AttachmentBytes",
    "AttachmentRef",
    "CreateOutcome",
    "EntityStore",
    "MoveOutcome",
    "OverlayOutcome",
    "SaveOutcome",
    "item_keys",
    "refuse_server_owned",
]
