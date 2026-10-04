"""EntityRouter — the MCP verbs over :class:`~a2kay.services.entity_store.EntityStore`.

Generic CRUD over any registered type, keyed by ``(type, id)``. The router knows the
wire: which arguments an agent may send, what shape comes back, what is audited, and
what is announced on the change bus. It does not know where anything is stored.

Every ``Path`` operation — pattern resolution, templates, atomic writes, the
version precondition, id minting, attachment bytes, relocation, index refresh —
belongs to the store. What stays here is the part that is genuinely about the verb:

1. normalizing what arrived off the wire (one notion of absence, once),
2. the graph POLICY checks — may this type sit under that parent, would deleting this
   orphan a structural child — which are about what an entity may *be*,
3. the mapping between the wire's ``frontmatter`` and the entity's fields and meta
   (entity-is-fields-and-meta D9), until ``mcp-wire-v2`` changes the wire,
4. ``@audited`` (ADR 0011) and the post-commit ``ChangeEvent``.

A write takes the store's critical section for its whole body (``async with
store.write():``), not per call: a create composes, writes, attaches, emits companions
and re-indexes, and per-call locking would let another writer land between any two.
"""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING, Annotated, Any

from lean_wire import is_empty
from pydantic import BaseModel, ConfigDict, Field

from a2kay.core import attachments as att
from a2kay.core import vault_paths
from a2kay.core.entity import Projection, parse_timestamp, projection_of
from a2kay.core.events import ChangeEventBus, publish_change
from a2kay.core.typed_errors import NotFoundError, ValidationError, VersionConflictError
from a2kay.core.uri import canonical_id
from a2kay.core.uri import parse as parse_uri
from a2kay.core.uri import ref as entity_ref
from a2kay.routers import _base as verb
from a2kay.routers._entity_helpers import EntityHelpers, conflict_current, frontmatter_out, reject_double_escaped
from a2kay.services.audit_middleware import audited
from a2kay.services.files.store import VaultEntityStore
from a2kay.wire.models import (
    CreateResult,
    DeleteResult,
    DownloadResult,
    EntityRead,
    MoveResult,
    ResourceLink,
    WriteResult,
)

if TYPE_CHECKING:
    from collections.abc import Mapping
    from pathlib import Path

    from a2kay.core.entity import Entity
    from a2kay.core.uri import EntityURI
    from a2kay.core.write_scope import WriteScope
    from a2kay.services.entity_store import EntityStore
    from a2kay.services.graph_store import GraphReads, GraphStore
    from a2kay.services.indexes import SearchWriter
    from a2kay.services.ontology_store import OntologyStore
    from a2kay.services.validation import ValidationService


# CLI-only surface (lean-mcp-surface D-4). ``surfaces=("cli",)`` mounts a verb on
# the CLI ONLY — off the MCP agent surface AND off the HTTP API. The verb + its
# behavior stay; only its MCP visibility is removed (internal callers unaffected).

# CLI + internal-spoke surface. Demoted off the agent MCP surface (the lean-surface
# freeze pins MCP only), but kept on the HTTP ``api`` surface so in-process loopback
# jobs (a2kay-job-loopback / ADR-0029) can invoke it over the internal UDS spoke —
# the loopback ctx calls the canonical verb, not the Python method, and only
# LISTED-on-api verbs are mounted on that spoke (no hidden-route mode yet). This keeps the
# job transport working without re-exposing the verb to agents.
_SPOKE: tuple[verb.Surface, ...] = ("cli", "api")


class EntityRouter(EntityHelpers, verb.Router):
    slug = "entity"

    def __init__(
        self,
        *,
        vault_root: Path,
        ontology: OntologyStore,
        validation: ValidationService,
        graph: GraphStore,
        instance: str = "default",
        search: SearchWriter | None = None,
        write_scope: WriteScope | None = None,
        events: ChangeEventBus | None = None,
        store: EntityStore | None = None,
    ) -> None:
        super().__init__()
        self._vault = vault_root
        self._ontology = ontology
        self._graph: GraphReads = graph  # reads only (architecture review 4)
        self._instance = instance
        # Documents and every write. The router holds no vault path of its own beyond
        # the one it passes here; `store` is injectable so a test can drive the verbs
        # against an in-memory adapter with no vault on disk.
        self._store: EntityStore = store or VaultEntityStore(
            vault_root=vault_root,
            ontology=ontology,
            validation=validation,
            graph=graph,
            instance=instance,
            search=search,
            write_scope=write_scope,
        )
        # Post-commit change bus (change-events). Optional like search: a write
        # publishes a ChangeEvent after it commits, and the in-serve dispatcher
        # subscribes. No bus (CLI / unit tests) → publishing is a no-op.
        self._events = events

    # --- reads ------------------------------------------------------------

    @verb.read()
    @audited("entity.read")
    async def read(self, *, type_: Annotated[str, Field(alias="type")], id_: Annotated[str, Field(alias="id")]) -> EntityRead:
        """Read one entity by ``type`` and ``id``: frontmatter, body, path, and the URIs
        linking to it (``backlinks``) and from it (``outgoing``). Pass the returned
        ``version`` to ``entity_update``.
        """
        ref = entity_ref(type_, id_)
        entity = self._store.get(ref)
        uri = str(ref)
        return EntityRead(
            uri=uri,
            type=entity.type,
            id=entity.id,
            path=self._store.locate(ref),
            frontmatter=frontmatter_out(entity),
            body=entity.body,
            version=entity.meta.version if entity.meta is not None else "",
            # One entry per linked entity, in edge order: containment plus a body
            # mention are two edges and one neighbour.
            backlinks=list(dict.fromkeys(e.source_uri for e in self._graph.backlinks(uri))),
            outgoing=list(dict.fromkeys(e.target_uri for e in self._graph.outgoing(uri) if e.target_uri)),
            meta=meta_envelope(entity),
        )

    # --- writes -----------------------------------------------------------

    @verb.write()
    @audited("entity.create")
    async def create(
        self,
        *,
        type_: Annotated[str, Field(alias="type")],
        id_: Annotated[str | None, Field(alias="id")] = None,
        slug: str | None = None,
        parent: str | None = None,
        frontmatter: dict[str, Any] | None = None,
        body: str | None = None,
        args: dict[str, Any] | None = None,
        file_path: str | None = None,
        attachment_name: str | None = None,
        attachment_media_type: str | None = None,
        attachment_role: str = "supporting",
    ) -> CreateResult:
        """Create an entity of ``type``. ``id`` is minted when omitted (``slug`` names a
        slug-named kind); a nested kind needs ``parent`` (``type/id``). ``frontmatter``
        holds its fields; ``file_path`` attaches a local file. Returns the new ``version``.
        """
        reject_double_escaped(body)
        # Normalized once, here at the verb: everything below takes plain values, so
        # nothing downstream can disagree about what an absent value means.
        # `is_empty`, not `is None`: an agent that sends `id: ""` means the same thing as
        # one that omits it, and the guard used to disagree — `"" is None` is False, so
        # nothing minted, `{id}` rendered empty, and the path came out
        # `Projects/-alpha/README.md` with a leading hyphen while the URI said `alpha`.
        supplied_id = None if is_empty(id_) else canonical_id(id_)
        incoming = _split_frontmatter(frontmatter or {}, creating=True)
        args_parent = _args_parent(args)  # validated even when `parent` is given
        parent_text = parent or args_parent or incoming.parent
        schema = self._schema(type_)
        if supplied_id is None and slug and not ({"id", "n"} & set(schema.placement.placeholders)):
            # A slug-named kind is named by its id; the wire's `slug` is that id.
            supplied_id = canonical_id(slug)
        async with self._store.write():
            self._check_composition_or_raise(child_type=type_, parent_ref=parent_text)
            outcome = self._store.create(
                type_,
                id_=supplied_id,
                parent=self._parent_address(parent_text),
                fields=incoming.fields,
                body=body,
                created=incoming.created,
            )
            entity = outcome.entity
            if incoming.projection is not None:
                entity = self._store.set_projection(entity.ref, incoming.projection).entity
            if file_path is not None:
                self._store.attach(
                    entity.ref,
                    file_path=file_path,
                    name=attachment_name,
                    media_type=attachment_media_type,
                    role=attachment_role,
                )
                # Re-read: the attachment changed the entity, so the version the caller
                # is handed must be the one stored now, not before.
                entity = self._store.get(entity.ref)
            path = self._store.locate(entity.ref)
            emitted = [self._store.locate(c.ref) for c in outcome.companions]
        publish_change(self._events, entity.ref, "created", instance=self._instance)
        return CreateResult(
            uri=str(entity.ref),
            id=entity.id,
            path=path,
            version=entity.meta.version if entity.meta is not None else "",
            emitted=emitted,
        )

    @verb.write()
    @audited("entity.update")
    async def update(
        self,
        *,
        type_: Annotated[str, Field(alias="type")],
        id_: Annotated[str, Field(alias="id")],
        version: str,
        frontmatter: dict[str, Any] | None = None,
        body: str | None = None,
        force: bool = False,
        file_path: str | None = None,
        attachment_name: str | None = None,
        attachment_media_type: str | None = None,
        attachment_role: str = "supporting",
    ) -> WriteResult:
        """Update an entity. ``version`` (from ``entity_read``) is required; a stale one is
        refused with the current state. ``frontmatter`` is MERGED: keys you do not send
        are kept. ``body``, when sent, replaces the body. ``force`` skips the version check.
        """
        reject_double_escaped(body)
        ref = entity_ref(type_, id_)
        incoming = _split_frontmatter(self._without_unchanged_attachments(ref, frontmatter or {}), creating=False)
        async with self._store.write():
            try:
                outcome = self._store.save(ref, set=incoming.fields, body=body, if_version=version, force=force)
            except VersionConflictError as exc:
                if exc.current is not None:
                    exc.details["current"] = conflict_current(exc.current)
                raise
            entity = outcome.entity
            changed = outcome.changed
            if incoming.projection is not None:
                projected = self._store.set_projection(ref, incoming.projection)
                entity, changed = projected.entity, changed or projected.changed
            if file_path is not None:
                self._store.attach(
                    ref,
                    file_path=file_path,
                    name=attachment_name,
                    media_type=attachment_media_type,
                    role=attachment_role,
                )
                entity = self._store.get(ref)
                changed = True
            path = self._store.locate(ref)
        # An unchanged write is not a change: no event, so a trigger cannot re-fire on
        # an agent's identical resend of its own output.
        if changed:
            publish_change(self._events, ref, "updated", instance=self._instance)
        version_out = entity.meta.version if entity.meta is not None else ""
        return WriteResult(uri=str(ref), path=path, version=version_out, changed=changed, warnings=[])

    @verb.write(surfaces=_SPOKE)
    @audited("entity.write_distilled")
    async def write_distilled(
        self,
        *,
        type_: Annotated[str, Field(alias="type")],
        id_: Annotated[str, Field(alias="id")],
        body: str,
        frontmatter: dict[str, Any] | None = None,
    ) -> WriteResult:
        """Write an entity's ``*.distilled.md`` overlay sibling (distilled-overlay).

        The overlay is a regen target (ADR 0016), not an entity: it is anchored on an
        existing entity (missing → ``not_found``) and written at the entity file's stem
        plus ``.distilled.md`` (e.g. ``me.md`` → ``me.distilled.md``), so it can only
        ever append the suffix and never clobber the kernel.

        Deliberately diverges from the create/update post-commit shape: overlays are
        indexer-skipped, so the store refreshes no derived model for them and this
        publishes no ChangeEvent (a distilled write must never reach the trigger bus, or
        a regen job could re-fire on its own output). Still ``@audited``
        (accountability) and still inside the store's write scope (single-writer).
        """
        reject_double_escaped(body)
        ref = entity_ref(type_, id_)
        async with self._store.write():
            overlay = self._store.write_overlay(ref, suffix=vault_paths.DERIVED_SUFFIX, fields=frontmatter or {}, body=body)
        return WriteResult(uri=str(ref), path=overlay.location, version=overlay.version, changed=True, warnings=[])

    @verb.write()
    @audited("entity.delete")
    async def delete(
        self,
        *,
        type_: Annotated[str, Field(alias="type")],
        id_: Annotated[str, Field(alias="id")],
        version: str | None = None,
        force: bool = False,
    ) -> DeleteResult:
        """Delete an entity. Refused while other entities require it unless ``force``;
        a forced delete lists those in ``dangling_referrers``.
        """
        ref = entity_ref(type_, id_)
        uri = str(ref)
        async with self._store.write():
            required_referrers = self._required_referrers(uri)
            if required_referrers and not force:
                msg = f"referenced_required: {type_}/{id_}"
                raise ValidationError(
                    msg,
                    details={"reason": "referenced_required", "referrers": required_referrers},
                )
            self._store.remove(ref, if_version=version, force=force)
        publish_change(self._events, ref, "deleted", instance=self._instance)
        return DeleteResult(deleted=uri, dangling_referrers=required_referrers)

    @verb.write()
    @audited("entity.move")
    async def move(
        self,
        *,
        type_: Annotated[str, Field(alias="type")],
        id_: Annotated[str, Field(alias="id")],
        new_parent: str | None = None,
        version: str | None = None,
        force: bool = False,
    ) -> MoveResult:
        """Move an entity under ``new_parent`` (``type/id``). The id is kept, so links to
        it stay valid.
        """
        # ``move`` is id-PRESERVING relocation (ADR 0026/0030): it changes an entity's
        # location (``new_parent``) but never its id. Because links are id-anchored
        # (`[[type/id|name]]`) and the id does not change, a move rewrites zero
        # referrers. Re-identifying an entity (changing its id) is a separate future
        # operation — it would have to rewrite both frontmatter refs AND wikilinks,
        # which the removed referrer-rewrite never did.
        ref = entity_ref(type_, id_)
        async with self._store.write():
            old_path = self._store.locate(ref)
            self._store.move(ref, parent=self._parent_address(new_parent), if_version=version, force=force)
            new_path = self._store.locate(ref)
        uri = str(ref)
        publish_change(self._events, ref, "moved", instance=self._instance, old_uri=uri)
        return MoveResult(uri=uri, old_path=old_path, new_path=new_path)

    # --- attachments (entity-attachments) ---------------------------------

    @verb.read()
    @audited("entity.download")
    async def download(
        self,
        *,
        type_: Annotated[str, Field(alias="type")],
        id_: Annotated[str, Field(alias="id")],
        name: str | None = None,
        format_: Annotated[str, Field(alias="format")] = "bytes",
    ) -> DownloadResult:
        """Return an attachment of ``(type, id)``, node-scoped and vault-confined.

        ``name`` picks the attachment (else the sole one, else ``ambiguous_attachment``).
        The resolved path is boundary-checked BEFORE any read (``attachment_out_of_bounds``).
        ``format="bytes"`` returns the bytes under the 1 MiB wire ceiling; ``format="link"``
        returns a durable ``kay://attachment/...`` resource_link, no bytes (F1).
        """
        if format_ not in {"bytes", "link"}:
            msg = f"unknown download format: {format_!r}"
            raise ValidationError(
                msg,
                details={"reason": "invalid_format", "allowed": ["bytes", "link"]},
            )
        ref = entity_ref(type_, id_)
        if format_ == "link":
            located = self._store.describe_attachment(ref, name)
            link = ResourceLink(uri=located.uri, name=located.name, media_type=located.media_type, size=located.size)
            return DownloadResult(filename=located.filename, name=located.name, media_type=located.media_type, link=link)
        found = self._store.read_attachment(ref, name)
        return DownloadResult(filename=found.filename, name=found.name, bytes=found.data, media_type=found.media_type)

    @verb.read()
    @audited("entity.fetch_resource")
    async def fetch_resource(self, *, uri: str) -> DownloadResult:
        """Resolve a ``kay://attachment/{type}/{id}/{name}`` resource_link to bytes (F1/D2).

        The additive agent-facing retrieval verb (no Claude client auto-fetches a link).
        Reuses download's one code path — the store's ``read_attachment``, which does the
        parse + select + ``resolve_within`` boundary check before any read, and applies
        the 1 MiB ceiling. Attachment-only (entity markdown stays ``read`` /
        ``kay://entity``).
        """
        type_, id_, name = att.parse_attachment_uri(uri)
        found = self._store.read_attachment(entity_ref(type_, id_), name)
        return DownloadResult(filename=found.filename, name=found.name, bytes=found.data, media_type=found.media_type)

    tools = (read, create, update, delete, move, write_distilled, download, fetch_resource)

    def _without_unchanged_attachments(self, ref: EntityURI, frontmatter: dict[str, Any]) -> dict[str, Any]:
        """Drop an ``attachments`` key that equals the stored attachments (unchanged-attachments-pass).

        A read puts the attachments in ``frontmatter``, so an agent that edits one field
        and sends the mapping back sends them too. Unchanged, they are no write; a
        different list stays in, and is refused as a server-owned key.
        """
        if "attachments" not in frontmatter:
            return frontmatter
        meta = self._store.get(ref).meta
        stored: list[dict[str, Any]] = [a.model_dump() for a in meta.attachments] if meta is not None else []
        if frontmatter["attachments"] != stored:
            return frontmatter
        return {k: v for k, v in frontmatter.items() if k != "attachments"}

    def _parent_address(self, parent: str | None) -> EntityURI | None:
        """The wire's parent (``"136"``, ``"project/136"``, a uri) as an address."""
        if not parent:
            return None
        uri, _candidates = self._graph.resolve(parent, source_type="unknown")
        if uri is None:
            msg = f"parent not found or ambiguous: {parent}"
            raise NotFoundError(msg)
        return parse_uri(uri)


# --- the wire mapping, until mcp-wire-v2 (entity-is-fields-and-meta D9) -----------------


class _Incoming(BaseModel):
    """A wire ``frontmatter`` split into what the store takes."""

    model_config = ConfigDict(frozen=True, arbitrary_types_allowed=True)

    fields: dict[str, Any]
    created: datetime | None = None
    projection: Projection | None = None
    parent: str | None = None


def _split_frontmatter(frontmatter: Mapping[str, Any], *, creating: bool) -> _Incoming:
    """Fields, a ``created`` seed, projection state and a parent, from a wire mapping.

    ``type``, ``id`` and ``updated`` are dropped: the verb's own arguments and the
    store's stamp decide them. ``created`` seeds a create and is dropped on an update.
    ``attachments`` is refused (attachments are written by attaching), and so is
    ``parent`` on an update (an entity changes parent by ``entity.move``).
    """
    refused = sorted({"attachments"} & frontmatter.keys() | ({"parent"} & frontmatter.keys() if not creating else set()))
    if refused:
        msg = f"server_owned_key: {refused} are written by the server, never as fields"
        raise ValidationError(msg, details={"reason": "server_owned_key", "keys": refused})
    owned = {"type", "id", "updated", "created", "parent", "projection_status", "projection"}
    fields = {k: v for k, v in frontmatter.items() if k not in owned}
    projection = (
        projection_of(frontmatter.get("projection_status"), frontmatter.get("projection")) if "projection_status" in frontmatter else None
    )
    parent = frontmatter.get("parent")
    return _Incoming(
        fields=fields,
        created=parse_timestamp(frontmatter.get("created")) if creating else None,
        projection=projection,
        parent=str(parent) if creating and parent else None,
    )


def _args_parent(args: Mapping[str, Any] | None) -> str | None:
    """``args.parent``; any other ``args`` key is refused — a name renders from the entity."""
    if not args:
        return None
    unexpected = sorted(set(args) - {"parent"})
    if unexpected:
        msg = (
            f"args_unexpected_keys: {unexpected} — args takes only `parent`; an entity's file name "
            "renders from its id and title, and its content goes in frontmatter"
        )
        raise ValidationError(msg, details={"reason": "args_unexpected_keys", "keys": unexpected})
    parent = args.get("parent")
    return str(parent) if parent else None


def meta_envelope(entity: Entity) -> dict[str, Any]:
    """The read's additive ``meta`` envelope, from the entity's typed meta.

    ``attachments`` as ``{count, has_raw, names}`` when there are any; ``projection`` as
    ``{status, engine?, fidelity?}`` for a projecting entity. ``{}`` when neither applies.
    """
    out: dict[str, Any] = {}
    meta = entity.meta
    if meta is None:
        return out
    if meta.attachments:
        names = [a.name for a in meta.attachments]
        out["attachments"] = {"count": len(names), "has_raw": True, "names": names}
    if meta.projection is not None:
        projection: dict[str, Any] = {"status": meta.projection.status}
        if meta.projection.engine is not None:
            projection["engine"] = meta.projection.engine
        if meta.projection.fidelity is not None:
            projection["fidelity"] = meta.projection.fidelity
        out["projection"] = projection
    return out


__all__ = ["EntityRouter"]
