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

**What a write looks like.** A caller names the keys it is changing — ``fields``, ``add``, ``remove``,
``body`` — and never assembles a frontmatter mapping. That is not convenience:
``Document.with_frontmatter`` deletes every key it is not handed, along with the comments
attached to them, and four call sites used to have to remember it. Under a patch
interface there is no caller that could forget.

**What crosses out.** An ``Entity`` — ``type · id · parent · fields · body · meta`` —
never a ``Document``. Comments and key order are the file's, and stay in the file store,
which rewrites only the keys a write names.

**Two adapters, one interface.** :class:`~a2kay.services.files.store.VaultEntityStore`
over the filesystem — the file storage, which alone knows how an entity looks on disk
(ADR 0036) — and :class:`~a2kay.services.entity.memory.MemoryEntityStore` for
tests, which is what lets a test about cardinality stop writing markdown.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

from pydantic import BaseModel, ConfigDict

from a2kay.core.entity import SERVER_OWNED, AttachmentEntry, AttachmentProjection, Entity
from a2kay.core.typed_errors import DuplicateValueError, LinkTargetKindError, ServerOwnedKeyError, ValidationFailedError

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable, Mapping, Sequence
    from contextlib import AbstractAsyncContextManager

    from a2kay.core.schema import EntityType
    from a2kay.core.uri import EntityURI
    from a2kay.services.validation import ValidationResult


def refuse_blocked(result: ValidationResult) -> list[str]:
    """Refuse a write whose validation returned ``block`` (validation-service).

    ``validation_failed`` with every blocking finding, so the caller fixes them in one
    go; ``link_target_kind`` instead when every one is a link to a kind its field does
    not take. A domain invariant, so both stores call it.

    A write that passes returns the advice it earned (ADR 0052): each warning a write may report,
    as ``check: reason``, for the result's ``warnings``; never silently dropped.
    """
    if not result.is_block:
        return write_warnings(result)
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


#: Warnings about a file's own state that the doctor reports and a write does not (ADR 0052): a value
#: the file already held that does not fit (`type_coerce`; a value a write sends is `wrong_type`), and
#: the ones about a vault rather than the entity written.
DOCTOR_ONLY: frozenset[str] = frozenset(
    {
        "type_coerce",
        "schema_drift",
        "shadowed_name",
        "id_written_twice",
        "unplaced_file",
        "type_mismatch",
        "schema_shape_mismatch",
        "thread_missing",
        "excerpt_missing",
    }
)


def write_warnings(result: ValidationResult) -> list[str]:
    """The warnings of ``result`` a write reports: every one but the doctor's own."""
    return [f"{f.check}: {f.reason}" for f in result.warnings if f.check not in DOCTOR_ONLY]


def refuse_server_owned(keys: Iterable[str]) -> None:
    """Refuse a field write that names a server-owned key (entity-is-fields-and-meta D2).

    A domain invariant, so both stores call it.
    """
    owned = sorted(set(keys) & SERVER_OWNED)
    if owned:
        msg = f"server_owned_key: {owned} are written by the server, never as fields"
        raise ServerOwnedKeyError(msg, details={"keys": owned})


def refuse_handle(schema: EntityType, keys: Iterable[str]) -> None:
    """Refuse a field write naming ``handle`` on a kind that keeps one: the server numbers it (ADR 0050)."""
    if schema.handle is not None and "handle" in set(keys):
        msg = f"server_owned_key: ['handle'] is minted per parent by the server, never written as a field of a {schema.name}"
        raise ServerOwnedKeyError(
            msg, hint="leave handle out; it is minted under the parent and re-minted on a move", details={"keys": ["handle"]}
        )


def duplicate_value(schema: EntityType, fields: Mapping[str, object], held: Callable[[str, str], Iterable[str]], ref: EntityURI) -> None:
    """Refuse a value another entity of the kind already holds in a ``unique`` field.

    ``held(field, value)`` names the entities that hold it; the store answers from
    wherever it keeps them. A domain invariant, so both stores call it.
    """
    for group in schema.unique_keys:
        values = [fields.get(name) for name in group]
        if any(v is None or (isinstance(v, str) and not v.strip()) for v in values):
            continue
        # A compound group is refused only when one entity holds every member's value.
        others = set.intersection(*({uri for uri in held(name, str(v)) if uri != str(ref)} for name, v in zip(group, values, strict=True)))
        if others:
            existing = min(others)
            name = " + ".join(group)
            shown = ", ".join(repr(v) for v in values)
            msg = f"duplicate_value: {existing} already has {name} {shown}"
            raise DuplicateValueError(
                msg,
                hint=f"link {existing} instead of creating a second {schema.name}",
                details={"field": name, "existing": existing},
            )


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
    #: The advice the write earned (``check: reason``), which the result carries (ADR 0052).
    warnings: list[str] = []


class CreateOutcome(BaseModel):
    """The created entity and every companion the create emitted with it."""

    model_config = ConfigDict(frozen=True)

    entity: Entity
    companions: list[Entity] = []
    #: The advice the write earned (``check: reason``), which the result carries (ADR 0052).
    warnings: list[str] = []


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

    def recover_entities(self, type_: str) -> list[Entity]:
        """Read a kind from source files and repair missing index rows, inside ``write()``.

        Used when a composed write may have stopped after saving a file but before indexing it.
        """
        ...

    def create(
        self,
        type_: str,
        *,
        id_: str | None = None,
        parent: EntityURI | None = None,
        fields: Mapping[str, object] = {},
        body: str | None = None,
        dry_run: bool = False,
    ) -> CreateOutcome:
        """Create an entity of ``type_``. ``dry_run`` runs every check and stores nothing: the outcome is the entity
        that would be written, with no companions.

        ``id_`` absent: a numbered kind mints one; a slug-named kind takes the slug of
        ``fields["title"]``; with neither, ``id_required``.
        """
        ...

    def save(
        self,
        ref: EntityURI,
        *,
        fields: Mapping[str, object] = {},
        add: Mapping[str, object] = {},
        remove: Mapping[str, object] = {},
        body: str | None = None,
        if_version: str | None = None,
        force: bool = False,
        anchored: Mapping[str, object] = {},
        dry_run: bool = False,
    ) -> SaveOutcome:
        """Patch an entity's fields and body (``dry_run``: check, store nothing), as :func:`a2kay.core.writes.field_patch.apply_patch` says.

        ``anchored`` holds link fields the caller did not send, re-written in anchored form
        (links-as-values D7a). They are written only when ``fields``/``add``/``remove``/``body``
        change something: anchoring alone never makes a write.
        """
        ...

    def record_projection(
        self, ref: EntityURI, name: str, *, sha256: str | None, projection: AttachmentProjection, text: str | None
    ) -> bool:
        """Write attachment ``name``'s projection and record it on its entry, when the entry still holds
        the bytes ``sha256`` names (ADR 0054). Server-written: only the projection job calls it."""
        ...

    def read_projection(self, ref: EntityURI, name: str) -> str:
        """The text of attachment ``name``'s projection; ``not_found`` when none is written."""
        ...

    def record_attachments(self, ref: EntityURI, entries: Sequence[AttachmentEntry]) -> SaveOutcome:
        """Replace the attachment manifest — what a hash backfill writes. Bytes do not move."""
        ...

    def move(self, ref: EntityURI, *, parent: EntityURI | None, if_version: str | None = None, force: bool = False) -> MoveOutcome: ...

    def remove(self, ref: EntityURI, *, if_version: str | None = None, force: bool = False) -> None: ...

    def write_overlay(self, ref: EntityURI, *, suffix: str, fields: Mapping[str, object] = {}, body: str = "") -> OverlayOutcome: ...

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
    "refuse_server_owned",
]
