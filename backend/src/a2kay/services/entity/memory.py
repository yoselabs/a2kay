"""``MemoryEntityStore`` — the same interface, with no filesystem under it.

Most of a2kay's test files build a real vault on disk, because for a long time there was
no other way to reach a verb: a test about cardinality had to write markdown. This is the
second adapter, and having two is what makes the seam real rather than hypothetical.

**It holds entities, not documents** (entity-is-fields-and-meta D6): fields, body, parent
and meta, the domain model and nothing shaped like a file. A second storage that kept a
parsed markdown document would be a copy of the first one's file shape, and a test passing
against it would say little about any storage that is not a file.

**What it is faithful about**, because these are the store's own contract: key-level
patching and the keyed merge of inline items, version tokens and the ``if_version``
precondition, idempotent no-op detection, server-owned keys refused, ``created``/``updated``
stamped, attachment upsert-by-name, projection state, and the write
scope's mutual exclusion.

**What it deliberately is not.** It derives no index. The graph and search sidecars are
built by walking files, so an in-memory vault has nothing for them to walk — and faking
that would mean a second indexer that could disagree with the real one. A test that needs
backlinks, containment, ``graph.query`` or parent resolution still wants a real vault.
Comment preservation and file layout are the file storage's own behaviour and are tested
there.
"""

from __future__ import annotations

import contextlib
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import TYPE_CHECKING

from a2kay.core import version
from a2kay.core.entity import AttachmentEntry, AttachmentProjection, Entity, Meta, moved_stamp, server_owned_frontmatter
from a2kay.core.ids import dated_id
from a2kay.core.link import parse_link_fields, render_link_fields
from a2kay.core.schema import require_type
from a2kay.core.schema.aspects import attached
from a2kay.core.typed_errors import IdExistsError, IdRequiredError, InvalidArgumentError, NotFoundError, VersionConflictError
from a2kay.core.uri import EntityURI
from a2kay.core.uri import ref as entity_ref
from a2kay.core.vault.attachments import WIRE_BYTES_LIMIT, attachment_uri
from a2kay.core.vault.slug import slugify
from a2kay.core.writes.field_patch import apply_patch
from a2kay.services.content_checks import EntityNames, plain_quotes
from a2kay.services.entity.store import (
    AttachmentBytes,
    AttachmentRef,
    CreateOutcome,
    MoveOutcome,
    OverlayOutcome,
    SaveOutcome,
    duplicate_value,
    refuse_blocked,
    refuse_server_owned,
)
from a2kay.vaultfiles import attachments as rules
from a2kay.vaultfiles.attachments import wire_too_large

if TYPE_CHECKING:
    import asyncio
    from collections.abc import AsyncGenerator, Mapping, Sequence
    from contextlib import AbstractAsyncContextManager

    from a2kay.core.schema import EntityType
    from a2kay.services.ontology_store import OntologyStore
    from a2kay.services.validation import ValidationService


@dataclass
class _Held:
    """One entity as this adapter keeps it."""

    type: str
    id: str
    parent: EntityURI | None
    fields: dict[str, object]
    body: str
    created: datetime
    updated: datetime
    attachments: list[AttachmentEntry] = field(default_factory=list)
    blobs: dict[str, bytes] = field(default_factory=dict)
    #: Each attachment's projection text, by the attachment's name.
    projections: dict[str, str] = field(default_factory=dict)
    aspects: list[str] = field(default_factory=list)

    def entity(self) -> Entity:
        ref = EntityURI(type=self.type, id=self.id)
        draft = Entity(type=self.type, id=self.id, parent=self.parent, fields=self.fields, body=self.body, meta=self._meta("", ref))
        stored = {**render_link_fields(self.fields), **server_owned_frontmatter(draft)}
        return draft.model_copy(update={"meta": self._meta(version.version_of(stored, self.body), ref)})

    def _meta(self, version_: str, ref: EntityURI) -> Meta:
        return Meta(
            uri=str(ref),
            version=version_,
            created=self.created,
            updated=self.updated,
            attachments=list(self.attachments),
            aspects=list(self.aspects),
        )


class MemoryEntityStore:
    """:class:`~a2kay.services.entity.store.EntityStore` over a dict."""

    def __init__(
        self,
        *,
        ontology: OntologyStore,
        validation: ValidationService,
        instance: str = "memory",
    ) -> None:
        import asyncio as _asyncio  # noqa: PLC0415 — a lock is only needed once there is a loop

        self._ontology = ontology
        self._validation = validation
        self._instance = instance
        self._held: dict[str, _Held] = {}
        self._overlays: dict[str, tuple[dict[str, object], str]] = {}
        self._lock: asyncio.Lock = _asyncio.Lock()
        self._minted: dict[str, int] = {}

    # --- the critical section ---------------------------------------------

    def write(self) -> AbstractAsyncContextManager[None]:
        return self._write_scope()

    @contextlib.asynccontextmanager
    async def _write_scope(self) -> AsyncGenerator[None]:
        async with self._lock:
            yield

    # --- reads ------------------------------------------------------------

    def _schema(self, type_: str) -> EntityType:
        return require_type(self._ontology.schemas, type_)

    def _require(self, ref: EntityURI) -> _Held:
        held = self._held.get(str(ref))
        if held is None:
            msg = f"not_found: {ref.type}/{ref.id}"
            raise NotFoundError(msg, details={"ref": f"{ref.type}/{ref.id}"})
        return held

    def get(self, ref: EntityURI) -> Entity:
        return self._require(ref).entity()

    def exists(self, ref: EntityURI) -> bool:
        return str(ref) in self._held

    def recover_entities(self, type_: str) -> list[Entity]:
        """The authoritative objects; this adapter has no derived index to repair."""
        self._schema(type_)
        return [held.entity() for held in self._held.values() if held.type == type_]

    def locate(self, ref: EntityURI) -> str:
        """The location the entity WOULD have, by the real pattern engine."""
        held = self._require(ref)
        schema = self._schema(ref.type)
        title = held.fields.get("title")
        args: dict[str, object] = {
            "id": held.id,
            "slug": slugify(str(title)) if title and "id" in schema.placement.placeholders else held.id,
        }
        if held.parent is not None:
            args["parent_path"] = f"{held.parent.type}/{held.parent.id}"
        try:
            return schema.placement.path_for(args)
        except (KeyError, ValueError):
            return f"{schema.name}/{held.id}.md"

    # --- writes -----------------------------------------------------------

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
        refuse_server_owned(fields)
        body = plain_quotes(body) if body is not None else None
        schema = self._schema(type_)
        title = fields.get("title")
        resolved_id = id_
        if resolved_id is None:
            if schema.id.type == "number":
                self._minted[type_] = self._minted.get(type_, 0) + 1
                resolved_id = str(self._minted[type_])
            elif schema.id.type == "slug" and title is not None and str(title).strip():  # a blank title names nothing
                resolved_id = slugify(str(title))
            elif schema.id.type in {"date", "instant"} and (derived := dated_id(schema, fields)) is not None:
                resolved_id = derived
            else:
                msg = f"id_required: a {type_} is named by its id; pass an id or a title"
                raise IdRequiredError(msg, details={"type": type_})
        if schema.placement.needs_parent and parent is None:
            msg = "this type requires a parent (file_pattern uses {parent_path})"
            raise InvalidArgumentError(msg, details={"argument": "parent"})
        ref = entity_ref(type_, resolved_id)
        if str(ref) in self._held:
            msg = f"id_exists: {type_}/{resolved_id}"
            raise IdExistsError(msg, details={"ref": f"{type_}/{resolved_id}"})
        now = datetime.now(UTC)
        held_fields = self._links(type_, fields)
        if schema.handle is not None and parent is not None:
            siblings = (
                handle if isinstance(handle := h.fields.get("handle"), int) else 0 for h in self._held.values() if h.parent == parent
            )
            held_fields = {**held_fields, "handle": 1 + max(siblings, default=0)}
        held = _Held(
            type=type_,
            id=resolved_id,
            parent=parent,
            fields=held_fields,
            body=body or "",
            created=now,
            updated=now,
            aspects=attached(held_fields, schema),
        )
        warnings = self._validate_or_raise(held)
        if dry_run:
            if id_ is None and schema.id.type == "number":
                self._minted[type_] -= 1
            return CreateOutcome(entity=held.entity(), warnings=warnings)
        self._held[str(ref)] = held
        return CreateOutcome(entity=held.entity(), warnings=warnings)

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
        refuse_server_owned([*fields, *add, *remove, *anchored])
        body = plain_quotes(body) if body is not None else None
        held = self._require(ref)
        patched = dict(held.fields)
        kinds = self._ontology.schemas.keys()
        specs = self._schema(ref.type).fields
        apply_patch(patched, specs, kinds, fields=self._links(ref.type, fields), add=self._links(ref.type, add), remove=remove)
        also = self._links(ref.type, anchored) if anchored else None
        return self._rewrite(
            ref,
            held,
            fields=patched,
            body=held.body if body is None else body,
            if_version=if_version,
            force=force,
            also=also,
            dry_run=dry_run,
        )

    def _links(self, type_: str, fields: Mapping[str, object]) -> dict[str, object]:
        """``fields`` with link field values as ``Link`` — what the file storage's parse gives."""
        return parse_link_fields(self._schema(type_).fields, fields, self._ontology.schemas.keys())

    def record_projection(
        self, ref: EntityURI, name: str, *, sha256: str | None, projection: AttachmentProjection, text: str | None
    ) -> bool:
        held = self._require(ref)
        entry = next((a for a in held.attachments if a.name == name), None)
        if entry is None or entry.sha256 != sha256:
            return False
        if text is not None:
            held.projections[name] = text
        held.attachments = [a.model_copy(update={"projection": projection}) if a.name == name else a for a in held.attachments]
        return True

    def read_projection(self, ref: EntityURI, name: str) -> str:
        held = self._require(ref)
        if name not in held.projections:
            msg = f"projection missing: {ref.type}/{ref.id} {name}"
            raise NotFoundError(msg, details={"ref": f"{ref.type}/{ref.id}", "name": name})
        return held.projections[name]

    def record_attachments(self, ref: EntityURI, entries: Sequence[AttachmentEntry]) -> SaveOutcome:
        held = self._require(ref)
        return self._rewrite(ref, held, attachments=list(entries))

    def _rewrite(
        self,
        ref: EntityURI,
        held: _Held,
        *,
        fields: dict[str, object] | None = None,
        body: str | None = None,
        attachments: list[AttachmentEntry] | None = None,
        if_version: str | None = None,
        force: bool = False,
        also: Mapping[str, object] | None = None,
        dry_run: bool = False,
    ) -> SaveOutcome:
        current = held.entity()
        candidate = _Held(
            type=held.type,
            id=held.id,
            parent=held.parent,
            fields=held.fields if fields is None else fields,
            body=held.body if body is None else body,
            created=held.created,
            updated=held.updated,
            attachments=held.attachments if attachments is None else attachments,
            blobs=held.blobs,
            projections=held.projections,
        )
        candidate.aspects = attached(
            candidate.fields, self._schema(held.type), held=held.aspects, installed=self._ontology.installed_plugins()
        )
        before = current.meta.version if current.meta is not None else None
        after = candidate.entity().meta
        if after is not None and after.version == before:
            return SaveOutcome(entity=current, changed=False)
        if if_version is not None and not force and if_version != before:
            msg = f"version conflict on {ref.id}"
            err = VersionConflictError(msg, details={"expected": if_version, "actual": before})
            err.current = current
            raise err
        if also:
            candidate.fields = {**candidate.fields, **also}  # anchoring rides on a real change only
        candidate.updated = datetime.now(UTC)
        warnings = self._validate_or_raise(candidate, before=current)
        if not dry_run:
            self._held[str(ref)] = candidate
        return SaveOutcome(entity=candidate.entity(), changed=True, warnings=warnings)

    def _check_version(self, ref: EntityURI, if_version: str | None, *, force: bool) -> None:
        current = self.get(ref)
        actual = current.meta.version if current.meta is not None else None
        if if_version is not None and not force and if_version != actual:
            msg = f"version conflict on {ref.id}"
            err = VersionConflictError(msg, details={"expected": if_version, "actual": actual})
            err.current = current
            raise err

    def move(self, ref: EntityURI, *, parent: EntityURI | None, if_version: str | None = None, force: bool = False) -> MoveOutcome:
        held = self._require(ref)
        self._check_version(ref, if_version, force=force)
        if parent is not None and parent != held.parent:
            held.parent = parent
            held.updated = moved_stamp(held.updated)  # a move is a change: a writer holding the old version must re-read
        return MoveOutcome(entity=held.entity())

    def remove(self, ref: EntityURI, *, if_version: str | None = None, force: bool = False) -> None:
        self._require(ref)
        self._check_version(ref, if_version, force=force)
        del self._held[str(ref)]

    def write_overlay(self, ref: EntityURI, *, suffix: str, fields: Mapping[str, object] = {}, body: str = "") -> OverlayOutcome:
        location = self.locate(ref)
        stem, _, _ext = location.rpartition(".")
        body = plain_quotes(body)
        self._overlays[str(ref)] = (dict(fields), body)
        return OverlayOutcome(version=version.version_of(fields, body), location=f"{stem}{suffix}")

    # --- attachments ------------------------------------------------------

    def attach(
        self,
        ref: EntityURI,
        *,
        file_path: str | None = None,  # noqa: ARG002 — part of the interface; this adapter reads no files
        data: bytes | None = None,
        name: str | None = None,
        media_type: str | None = None,
        role: str = "supporting",
    ) -> AttachmentEntry:
        held = self._require(ref)
        if data is None or name is None:
            msg = "the in-memory store takes bytes directly: pass data and name"
            raise InvalidArgumentError(msg, details={"argument": "data"})
        existing = [a.stored() for a in held.attachments]
        entry = rules.prepare(existing, ref=f"{ref.type}/{ref.id}", data=data, name=name, media_type=media_type, role=role)
        held.blobs[entry.name] = data
        if rules.recorded(existing, entry.name) != entry.stored():
            held.attachments = [AttachmentEntry.model_validate(a) for a in rules.record(existing, entry)]
        return entry

    def describe_attachment(self, ref: EntityURI, name: str | None) -> AttachmentRef:
        chosen, data = self._pick(ref, name)
        entry = next((a for a in self._require(ref).attachments if a.name == chosen), None)
        return AttachmentRef(
            name=chosen,
            media_type=entry.media_type if entry is not None else None,
            uri=attachment_uri(ref.type, ref.id, chosen),
            filename=chosen,
            size=entry.size if entry is not None else len(data),
        )

    def read_attachment(self, ref: EntityURI, name: str | None, *, limit: int = WIRE_BYTES_LIMIT) -> AttachmentBytes:
        located = self.describe_attachment(ref, name)
        _chosen, data = self._pick(ref, name)
        if len(data) > limit:
            raise wire_too_large(len(data), limit, ref=f"{ref.type}/{ref.id}", name=located.name)
        return AttachmentBytes(
            name=located.name, media_type=located.media_type, uri=located.uri, filename=located.filename, size=len(data), data=data
        )

    # --- internals --------------------------------------------------------

    def _pick(self, ref: EntityURI, name: str | None) -> tuple[str, bytes]:
        held = self._require(ref)
        chosen = rules.choose(list(held.blobs), name, type_=ref.type, id_=ref.id)
        return chosen, held.blobs[chosen]

    def _validate_or_raise(self, held: _Held, *, before: Entity | None = None) -> list[str]:
        def holders(name: str, value: str) -> list[str]:
            return [uri for uri, other in self._held.items() if other.type == held.type and str(other.fields.get(name)) == value]

        above = self._held.get(str(held.parent)) if held.parent is not None else None
        names = EntityNames([other.entity() for other in self._held.values()], self._ontology.schemas)
        warnings = refuse_blocked(
            self._validation.validate_entity(
                held.entity(), parent=above.entity() if above is not None else None, names=names, held=before, writing=True
            )
        )
        duplicate_value(self._schema(held.type), held.fields, holders, entity_ref(held.type, held.id))
        return warnings


__all__ = ["MemoryEntityStore"]
