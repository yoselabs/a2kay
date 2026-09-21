"""EntityRouter — the MCP verbs over :class:`~a2kay.services.entity_store.EntityStore`.

Generic CRUD over any registered type, keyed by ``(type, id)``. The router knows the
wire: which arguments an agent may send, what shape comes back, what is audited, and
what is announced on the change bus. It does not know where anything is stored.

Every ``Path`` operation — pattern resolution, templates, atomic writes, the
``if_version`` precondition, id minting, attachment bytes, relocation, index refresh —
belongs to the store. What stays here is the part that is genuinely about the verb:

1. normalizing what arrived off the wire (one notion of absence, once),
2. the graph POLICY checks — may this type sit under that parent, would deleting this
   orphan a structural child — which are about what an entity may *be*,
3. the read-enricher pipeline, which is a projection for the MCP reader,
4. ``@audited`` (ADR 0011) and the post-commit ``ChangeEvent``.

A write takes the store's critical section for its whole body (``async with
store.write():``), not per call: a create composes, writes, attaches, emits companions
and re-indexes, and per-call locking would let another writer land between any two.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING, Annotated, Any

from lean_wire import is_empty
from page_tsv import Page
from pydantic import Field

from a2kay.core import attachments as att
from a2kay.core import vault_paths
from a2kay.core.events import ChangeEvent, ChangeEventBus, ChangeOp
from a2kay.core.typed_errors import ValidationError
from a2kay.core.uri import canonical_id
from a2kay.core.uri import ref as entity_ref
from a2kay.routers import _base as verb
from a2kay.routers._entity_helpers import EntityHelpers, reject_double_escaped
from a2kay.services.audit_middleware import audited
from a2kay.services.enrichers import DEFAULT_ENRICHERS, EnrichContext, run_enrichers
from a2kay.services.entity_store import VaultEntityStore
from a2kay.services.retrieval import Retrieval
from a2kay.wire.models import (
    CreateResult,
    DeleteResult,
    DownloadResult,
    EntityRead,
    EntitySummary,
    MoveResult,
    ResourceLink,
    WriteResult,
)

if TYPE_CHECKING:
    from pathlib import Path

    from a2kay.core.write_guard import WriteGuard
    from a2kay.services.enrichers import Enricher
    from a2kay.services.entity_store import EntityStore
    from a2kay.services.graph_store import GraphStore
    from a2kay.services.ontology_store import OntologyStore
    from a2kay.services.search.index import SearchStore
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
_SPOKE: tuple[str, ...] = ("cli", "api")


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
        search: SearchStore | None = None,
        write_guard: WriteGuard | None = None,
        events: ChangeEventBus | None = None,
        enrichers: list[Enricher] | None = None,
        store: EntityStore | None = None,
        retrieval: Retrieval | None = None,
    ) -> None:
        super().__init__()
        self._vault = vault_root
        self._ontology = ontology
        self._graph = graph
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
            write_guard=write_guard,
        )
        # Metadata reads that never open a file — `list_` is the only verb here that
        # wants one, and it wants nothing the index does not already hold.
        self._retrieval = retrieval or Retrieval(graph=graph, search=search)
        # First-party read-enricher pipeline (surface-hardening D). Package-registered
        # only — never vault-supplied. Defaults to the built-in set so standalone
        # construction (unit tests) still enriches; app wiring passes it explicitly.
        self._read_enrichers = DEFAULT_ENRICHERS if enrichers is None else enrichers
        # Post-commit change bus (change-events). Optional like search: a write
        # publishes a ChangeEvent after it commits, and the in-serve dispatcher
        # subscribes. No bus (CLI / unit tests) → publishing is a no-op.
        self._events = events

    def _publish_change(self, *, type_: str, id_: str, uri: str, op: ChangeOp, old_uri: str | None = None) -> None:
        """Publish a post-commit ChangeEvent (no-op when no bus is wired)."""
        if self._events is None:
            return
        self._events.publish(
            ChangeEvent(type_=type_, id=id_, uri=uri, op=op, instance=self._instance, at=datetime.now(UTC), old_uri=old_uri)
        )

    # --- reads ------------------------------------------------------------

    @verb.read()
    @audited("entity.read")
    async def read(self, *, type_: Annotated[str, Field(alias="type")], id_: Annotated[str, Field(alias="id")]) -> EntityRead:
        entity = self._store.get(entity_ref(type_, id_))
        # Read-enricher pipeline (surface-hardening D): runs after the entity and graph
        # are already in hand (no extra I/O), populating the additive `meta` envelope.
        meta = run_enrichers(EnrichContext(entity=entity, graph=self._graph), self._read_enrichers)
        uri = entity.uri or str(entity_ref(type_, id_))
        return EntityRead(
            uri=uri,
            type=entity.type,
            id=entity.id,
            path=entity.path or "",
            frontmatter=entity.frontmatter,
            body=entity.body,
            version=entity.version or "",
            backlinks=[e.source_uri for e in self._graph.backlinks(uri)],
            outgoing=[e.target_uri for e in self._graph.outgoing(uri) if e.target_uri],
            meta=meta,
        )

    @verb.read(surfaces=_SPOKE)
    @audited("entity.list")
    async def list_(self, *, type_: Annotated[str, Field(alias="type")], limit: int = 50, cursor: str | None = None) -> Page[EntitySummary]:
        """One page of a type's entities, from the index.

        Every field returned is a ``node`` column, and this used to answer by walking
        every ``.md`` in the vault and parsing the frontmatter of each row it kept —
        O(vault) disk reads per page. Ordering is by vault-relative path, the same order
        the walk produced, so a cursor issued by the old implementation still resumes in
        the right place.

        ``graph.query`` is a strict superset of this verb and will replace it
        (`a2kay-641.5`); it cannot yet, because `ctx.list()` is in the job rehydration map
        and the `graph_*` verbs deliberately are not.
        """
        self._schema(type_)  # unregistered type is an error, not an empty page
        return self._retrieval.list_by_type(type_, limit=limit, cursor=cursor)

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
        reject_double_escaped(body)
        # Normalized once, here at the verb: everything below takes plain values, so
        # nothing downstream can disagree about what an absent value means.
        # `is_empty`, not `is None`: an agent that sends `id: ""` means the same thing as
        # one that omits it, and the guard used to disagree — `"" is None` is False, so
        # nothing minted, `{id}` rendered empty, and the path came out
        # `Projects/-alpha/README.md` with a leading hyphen while the URI said `alpha`.
        supplied_id = None if is_empty(id_) else canonical_id(id_)
        fm: dict[str, Any] = frontmatter or {}
        extra: dict[str, Any] = args or {}
        effective_parent = parent or extra.get("parent") or fm.get("parent")
        async with self._store.write():
            self._check_composition_or_raise(child_type=type_, parent_ref=effective_parent)
            outcome = self._store.create(type_, id_=supplied_id, slug=slug, parent=parent, set=fm, body=body, args=extra)
            entity = outcome.entity
            if file_path is not None:
                self._store.attach(
                    entity.ref,
                    file_path=file_path,
                    name=attachment_name,
                    media_type=attachment_media_type,
                    role=attachment_role,
                )
                # Re-read: the attachment appended frontmatter, so the version the
                # caller is handed must be the one on disk now, not before.
                entity = self._store.get(entity.ref)
        uri = entity.uri or str(entity.ref)
        self._publish_change(type_=type_, id_=entity.id, uri=uri, op="created")
        return CreateResult(
            uri=uri,
            id=entity.id,
            path=entity.path or "",
            version=entity.version or "",
            emitted=outcome.emitted,
        )

    @verb.write()
    @audited("entity.update")
    async def update(
        self,
        *,
        type_: Annotated[str, Field(alias="type")],
        id_: Annotated[str, Field(alias="id")],
        frontmatter: dict[str, Any] | None = None,
        body: str | None = None,
        if_version: str | None = None,
        force: bool = False,
        file_path: str | None = None,
        attachment_name: str | None = None,
        attachment_media_type: str | None = None,
        attachment_role: str = "supporting",
    ) -> WriteResult:
        reject_double_escaped(body)
        ref = entity_ref(type_, id_)
        async with self._store.write():
            outcome = self._store.save(ref, set=frontmatter or {}, body=body, if_version=if_version, force=force)
            entity = outcome.entity
            changed = outcome.changed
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
        # An unchanged write is not a change: no event, so a trigger cannot re-fire on
        # an agent's identical resend of its own output.
        if changed:
            self._publish_change(type_=type_, id_=entity.id, uri=str(ref), op="updated")
        return WriteResult(uri=str(ref), path=entity.path or "", version=entity.version or "", changed=changed, warnings=[])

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
            overlay = self._store.write_overlay(ref, suffix=vault_paths.DERIVED_SUFFIX, set=frontmatter or {}, body=body)
        return WriteResult(uri=str(ref), path=overlay.path or "", version=overlay.version or "", changed=True, warnings=[])

    @verb.write()
    @audited("entity.delete")
    async def delete(
        self,
        *,
        type_: Annotated[str, Field(alias="type")],
        id_: Annotated[str, Field(alias="id")],
        if_version: str | None = None,
        force: bool = False,
    ) -> DeleteResult:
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
            self._store.remove(ref, if_version=if_version, force=force)
        self._publish_change(type_=type_, id_=ref.id, uri=uri, op="deleted")
        return DeleteResult(deleted=uri, dangling_referrers=required_referrers)

    @verb.write()
    @audited("entity.move")
    async def move(
        self,
        *,
        type_: Annotated[str, Field(alias="type")],
        id_: Annotated[str, Field(alias="id")],
        new_parent: str | None = None,
        if_version: str | None = None,
        force: bool = False,
    ) -> MoveResult:
        # ``move`` is id-PRESERVING relocation (ADR 0026/0030): it changes an entity's
        # location (``new_parent``) but never its id. Because links are id-anchored
        # (`[[type/id|name]]`) and the id does not change, a move rewrites zero
        # referrers. Re-identifying an entity (changing its id) is a separate future
        # operation — it would have to rewrite both frontmatter refs AND wikilinks,
        # which the removed referrer-rewrite never did.
        ref = entity_ref(type_, id_)
        async with self._store.write():
            outcome = self._store.move(ref, new_parent=new_parent, if_version=if_version, force=force)
        uri = str(ref)
        self._publish_change(type_=type_, id_=ref.id, uri=uri, op="moved", old_uri=uri)
        return MoveResult(uri=uri, old_path=outcome.old_path, new_path=outcome.entity.path or "")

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

    tools = (read, create, update, delete, move, list_, write_distilled, download, fetch_resource)


__all__ = ["EntityRouter"]
