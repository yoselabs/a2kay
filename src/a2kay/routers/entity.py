"""EntityRouter — the single write path into the vault.

Generic CRUD over any registered type, keyed by ``(type, id)``. Every write:

1. resolves the storage path through ``core.file_pattern`` (ADR 0012 D8),
2. runs ``ValidationService`` (warn-default; block raises ``ValidationError``),
3. writes atomically through ``core.frontmatter_io`` (optionally guarded by an
   ``if_version`` precondition — ADR 0020),
4. re-indexes the vault so backlinks + pending references stay consistent,
5. is audited via the ``@audited`` decorator (ADR 0011).

v0.1 re-indexes the whole vault after each write. That is idempotent and
correct; incremental single-entity indexing is a backlog optimization, not needed
at personal-vault scale. (Out-of-band edits are picked up by the on-serve
fs-watcher → reconcile; see ``services/watcher.py``.)
"""

from __future__ import annotations

from bisect import bisect_right
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Annotated, Any

from lean_wire import is_empty
from page_tsv import Page
from pydantic import BaseModel, Field

from a2kay.core import attachments as att
from a2kay.core import cursor as cursor_codec
from a2kay.core import file_pattern as fp
from a2kay.core import frontmatter_io, version
from a2kay.core.audit_middleware import audited
from a2kay.core.events import ChangeEvent, ChangeEventBus, ChangeOp
from a2kay.core.frontmatter_io import Document
from a2kay.core.typed_errors import ValidationError
from a2kay.core.uri import canonical_id
from a2kay.core.write_guard import WriteGuard, serialized_write
from a2kay.routers import _base as verb
from a2kay.routers._entity_attachments import AttachmentHelpers
from a2kay.routers._entity_helpers import EntityHelpers, now_iso, reject_double_escaped
from a2kay.routers.responses import (
    CreateResult,
    DeleteResult,
    DownloadResult,
    EntityRead,
    MoveResult,
    ResourceLink,
    WriteResult,
)
from a2kay.services.enrichers import DEFAULT_ENRICHERS, EnrichContext, run_enrichers
from a2kay.services.indexes import IndexSet

if TYPE_CHECKING:
    from pathlib import Path

    from a2kay.core.schema import EntityType
    from a2kay.services.enrichers import Enricher
    from a2kay.services.graph_store import GraphStore
    from a2kay.services.ontology_store import OntologyStore
    from a2kay.services.search.index import SearchStore
    from a2kay.services.validation import ValidationService


class EntitySummary(BaseModel):
    """Scalar row for ``entity.list`` — opts items into page-tsv encoding."""

    uri: str
    type: str
    id: str
    title: str | None = None
    path: str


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


class EntityRouter(AttachmentHelpers, EntityHelpers, verb.Router):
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
    ) -> None:
        super().__init__()
        self._vault = vault_root
        self._ontology = ontology
        self._validation = validation
        self._graph = graph
        self._instance = instance
        self._search = search
        # The derived read models, refreshed as one (see services/indexes). A verb
        # names the paths it touched; which models exist is decided here, once.
        self._indexes = IndexSet.of(vault_root, ontology, graph, search)
        # First-party read-enricher pipeline (surface-hardening D). Package-registered
        # only — never vault-supplied. Defaults to the built-in set so standalone
        # construction (unit tests) still enriches; app wiring passes it explicitly.
        self._read_enrichers = DEFAULT_ENRICHERS if enrichers is None else enrichers
        # One process-global guard shared across routers serializes writes at the
        # single DuckDB handle (ADR-0029 / job-spoke). Standalone construction
        # (unit tests) gets its own guard — there is no cross-router concurrency.
        self._write_guard = write_guard or WriteGuard()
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

    def _mark_pending_if_projecting(self, path: Path, schema: EntityType, *, attachment_role: str) -> None:
        """Set ``projection_status: pending`` when a NEW source attachment lands on a
        projecting kind (attachment-projection D-3).

        Runs inside the same ``@serialized_write`` verb as the store (WriteGuard-
        serialized), immediately after the attachment is recorded. Fires only when
        the kind declares ``projection`` AND the just-stored attachment carries the
        declared ``source_role`` — so a supporting sidecar never marks pending, and a
        non-projecting kind is untouched. NO conversion runs inline (that is the
        RCE/latency this change exists to remove); the projection job fills the body
        asynchronously. Idempotent: re-storing a source attachment simply re-marks
        pending, which the idempotent projection safely re-derives.
        """
        if schema.projection is None or attachment_role != schema.projection.source_role:
            return
        doc = frontmatter_io.read(path)
        if doc.frontmatter.get("projection_status") == "pending":
            return
        new_fm = {**doc.frontmatter, "projection_status": "pending"}
        frontmatter_io.write(path, doc.with_frontmatter(new_fm))
        self._refresh(changed=[str(path.relative_to(self._vault))])

    # --- reads ------------------------------------------------------------

    @verb.read()
    @audited("entity.read")
    async def read(self, *, type_: Annotated[str, Field(alias="type")], id_: Annotated[str, Field(alias="id")]) -> EntityRead:
        path = self._existing_path(type_, id_)
        doc = frontmatter_io.read(path)
        uri = self._uri(type_, id_)
        # Read-enricher pipeline (surface-hardening D): runs after the doc/graph are
        # already in hand (no extra I/O), populating the additive ``meta`` envelope.
        ctx = EnrichContext(type_=type_, id_=id_, doc=doc, graph=self._graph, uri=uri)
        meta = run_enrichers(ctx, self._read_enrichers)
        return EntityRead(
            uri=uri,
            type=type_,
            id=id_,
            path=str(path.relative_to(self._vault)),
            frontmatter=doc.frontmatter,
            body=doc.body,
            version=version.compute_version(doc),
            backlinks=[e.source_uri for e in self._graph.backlinks(uri)],
            outgoing=[e.target_uri for e in self._graph.outgoing(uri) if e.target_uri],
            meta=meta,
        )

    @verb.read(surfaces=_SPOKE)
    @audited("entity.list")
    async def list_(self, *, type_: Annotated[str, Field(alias="type")], limit: int = 50, cursor: str | None = None) -> Page[EntitySummary]:
        schema = self._schema(type_)
        # Sorted on the VAULT-RELATIVE path, which is also what the cursor keys on:
        # sorting the absolute paths happens to agree only because they share a prefix.
        all_rels = (str(path.relative_to(self._vault)) for path in self._vault.rglob("*.md"))
        rels = sorted(rel for rel in all_rels if fp.reverse_match(schema.file_pattern, rel) is not None)
        # Keyset, not offset: an offset shifts under any concurrent write — a file
        # created before the open cursor made the next page repeat one entry and drop
        # another off the end.
        after = cursor_codec.decode(cursor)
        start = bisect_right(rels, after) if after is not None else 0
        window = rels[start : start + limit]
        items: list[EntitySummary] = []
        for rel in window:
            p = self._vault / rel
            doc = frontmatter_io.read(p)
            id_ = str(doc.frontmatter.get("id") or p.stem)
            title = doc.frontmatter.get("title")
            items.append(
                EntitySummary(
                    uri=self._uri(type_, id_),
                    type=type_,
                    id=id_,
                    title=str(title) if title is not None else None,
                    path=rel,
                ),
            )
        next_cursor = cursor_codec.encode(window[-1]) if start + limit < len(rels) else None
        return Page(items=items, next_cursor=next_cursor)

    def _has_numeric_id_placeholder(self, schema: EntityType) -> bool:
        """True when the type's file_pattern carries an ``{id}`` or ``{n}`` slot.

        Only such types auto-mint (lean-mcp-surface D-2); the minted value is a
        vault-global numeric ordinal. A slug-only type (e.g. ``Notes/{slug}.md``)
        has no ``{id}``/``{n}`` placeholder and keeps requiring a slug. Width is
        independent: ``{id}`` mints ``str(n)``, ``{id:04}`` mints a zero-padded id.
        """
        return bool({"id", "n"} & set(fp.placeholders(schema.file_pattern)))

    def _mint_id(self, schema: EntityType) -> str:
        """Mint the next vault-global id for a numeric type (folds the old ``next_id``).

        ``max(existing numeric id/n for this type across the whole vault) + 1``, in
        **canonical** (unpadded) form — ADR 0032. The zero-padding a ``{n:04}`` pattern
        wants is applied by :func:`a2kay.core.file_pattern.resolve`, which formats the
        placeholder to its declared width, so minting a padded value here only ever
        produced an id that disagreed with the one the indexer derived. Ids are
        vault-global, never per-parent (§7 item 8). Called only inside the
        ``@serialized_write`` guard, so no reservation is needed and concurrent creates
        cannot collide.
        """
        highest = 0
        for p in self._vault.rglob("*.md"):
            rel = str(p.relative_to(self._vault))
            captures = fp.reverse_match(schema.file_pattern, rel)
            if captures is None:
                continue
            raw = captures.get("id") or captures.get("n")
            if raw and raw.isdigit():
                highest = max(highest, int(raw))
        return str(highest + 1)

    # --- writes -----------------------------------------------------------

    @verb.write()
    @audited("entity.create")
    @serialized_write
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
        schema = self._schema(type_)
        # Auto-mint (lean-mcp-surface D-2): when no id is supplied and the type's
        # file_pattern has an {id}/{n} placeholder, mint the next vault-global id
        # here — inside @serialized_write, so no reservation is needed and concurrent
        # creates cannot collide. A slug may still accompany it (it fills {slug}).
        # Slug-only types (no {id}/{n}) are never minted and still require a slug
        # (the error below).
        # `is_empty`, not `is None`: an agent that sends `id: ""` means the same thing
        # as one that omits it, and the guard used to disagree — `"" is None` is False,
        # so nothing minted, `{id}` rendered empty, and the path came out
        # `Projects/-alpha/README.md` with a leading hyphen while the URI said `alpha`.
        # One notion of absence per value (AGENTS.md §2), normalized once, here.
        minted_id = None if is_empty(id_) else canonical_id(id_)
        if minted_id is None and self._has_numeric_id_placeholder(schema):
            minted_id = self._mint_id(schema)
        resolved_id = minted_id or slug
        if not resolved_id:
            msg = "create requires id or slug"
            raise ValidationError(msg)
        # Normalized once, here at the verb: the helpers below take plain dicts, so
        # neither of them can disagree with this one about what an absent value means.
        fm: dict[str, Any] = frontmatter or {}
        extra: dict[str, Any] = args or {}
        effective_parent = parent or extra.get("parent") or fm.get("parent")
        self._check_composition_or_raise(child_type=type_, parent_ref=effective_parent)
        resolve_args = self._build_args(schema, id_=minted_id, slug=slug, parent=parent, extra=extra)
        path = self._path_for(schema, resolve_args)
        # An id collision is by (type, id) — independent of slug, which may differ.
        if path.exists() or self._graph.get_node(self._uri(type_, resolved_id)) is not None:
            msg = f"id_exists: {type_}/{resolved_id}"
            raise ValidationError(msg, details={"reason": "id_exists"})

        doc = self._compose_document(
            schema,
            type_=type_,
            id_=resolved_id,
            frontmatter=fm,
            body=body,
            # The verb's own params reach the template too: a caller passing
            # `parent=` never repeats it in `frontmatter`, so `parent: "{{ parent }}"`
            # had nothing to resolve against.
            params={"parent": effective_parent},
        )
        self._validate_or_raise(type_, doc)
        frontmatter_io.write(path, doc)
        if file_path is not None:
            data, default_name = self._read_ingest_file(file_path)
            self._attach(
                path,
                file=data,
                attachment_name=attachment_name or default_name,
                media_type=attachment_media_type,
                role=attachment_role,
            )
            self._mark_pending_if_projecting(path, schema, attachment_role=attachment_role)

        emitted = self._emit_companions(schema, parent_dir=path.parent)
        # Every file this verb wrote, not just the one it was asked for: `_refresh`
        # takes a COMPLETE statement of what moved, and a companion left out of it is
        # a file on disk that no index knows about.
        self._refresh(changed=[str(path.relative_to(self._vault)), *emitted])
        uri = self._uri(type_, resolved_id)
        self._publish_change(type_=type_, id_=resolved_id, uri=uri, op="created")
        return CreateResult(
            uri=uri,
            id=resolved_id,
            # Recompute from disk so the returned version reflects any attachment
            # frontmatter appended after the initial write.
            path=str(path.relative_to(self._vault)),
            version=version.version_of_file(path),
            emitted=emitted,
        )

    @verb.write()
    @audited("entity.update")
    @serialized_write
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
        path = self._existing_path(type_, id_)
        warnings: list[str] = []

        def merge(current: Document) -> Document:
            new_fm = {**current.frontmatter, **(frontmatter or {})}
            # System-managed timestamp (entity-crud): bump `updated`, preserve `created`.
            new_fm["updated"] = now_iso()
            merged = current.with_frontmatter(new_fm, body=body)
            self._validate_or_raise(type_, merged)
            return merged

        outcome = version.write_with_precondition(
            path,
            merge=merge,
            if_version=if_version,
            force=force,
            who=self._instance,
            when_iso=now_iso(),
        )
        result_version = outcome.version
        if file_path is not None:
            data, default_name = self._read_ingest_file(file_path)
            self._attach(
                path,
                file=data,
                attachment_name=attachment_name or default_name,
                media_type=attachment_media_type,
                role=attachment_role,
            )
            self._mark_pending_if_projecting(path, self._schema(type_), attachment_role=attachment_role)
            result_version = version.version_of_file(path)
        self._refresh(changed=[str(path.relative_to(self._vault))])
        uri = self._uri(type_, id_)
        self._publish_change(type_=type_, id_=id_, uri=uri, op="updated")
        return WriteResult(uri=uri, path=str(path.relative_to(self._vault)), version=result_version, warnings=warnings)

    @verb.write(surfaces=_SPOKE)
    @audited("entity.write_distilled")
    @serialized_write
    async def write_distilled(
        self,
        *,
        type_: Annotated[str, Field(alias="type")],
        id_: Annotated[str, Field(alias="id")],
        body: str,
        frontmatter: dict[str, Any] | None = None,
    ) -> WriteResult:
        """Write an entity's ``*.distilled.md`` overlay sibling (distilled-overlay).

        The overlay is a regen target (ADR 0016), not an entity: it is anchored on
        an existing entity (missing → ``not_found``) and written at the entity
        file's stem plus ``.distilled.md`` (e.g. ``me.md`` → ``me.distilled.md``),
        so it can only ever append the suffix and never clobber the kernel.

        Deliberately diverges from the create/update post-commit shape: overlays are
        indexer-skipped, so this does not refresh the derived models and does not
        publish a ChangeEvent (a distilled write must never reach the trigger bus, or
        a regen job could re-fire on its own output). Still ``@audited``
        (accountability) and ``@serialized_write`` (single-writer).
        """
        reject_double_escaped(body)
        anchor = self._existing_path(type_, id_)
        overlay = anchor.with_name(anchor.stem + ".distilled.md")
        doc = Document(frontmatter=frontmatter or {}, body=body)
        frontmatter_io.write(overlay, doc)
        return WriteResult(
            uri=self._uri(type_, id_),
            path=str(overlay.relative_to(self._vault)),
            version=version.compute_version(doc),
            warnings=[],
        )

    @verb.write()
    @audited("entity.delete")
    @serialized_write
    async def delete(
        self,
        *,
        type_: Annotated[str, Field(alias="type")],
        id_: Annotated[str, Field(alias="id")],
        if_version: str | None = None,
        force: bool = False,
    ) -> DeleteResult:
        path = self._existing_path(type_, id_)
        uri = self._uri(type_, id_)

        required_referrers = self._required_referrers(uri)
        if required_referrers and not force:
            msg = f"referenced_required: {type_}/{id_}"
            raise ValidationError(
                msg,
                details={"reason": "referenced_required", "referrers": required_referrers},
            )
        version.check_precondition(path, if_version, force=force)
        rel = str(path.relative_to(self._vault))
        path.unlink()
        self._refresh(removed=[rel])
        self._publish_change(type_=type_, id_=id_, uri=uri, op="deleted")
        return DeleteResult(deleted=uri, dangling_referrers=required_referrers)

    @verb.write()
    @audited("entity.move")
    @serialized_write
    async def move(
        self,
        *,
        type_: Annotated[str, Field(alias="type")],
        id_: Annotated[str, Field(alias="id")],
        new_parent: str | None = None,
        if_version: str | None = None,
        force: bool = False,
    ) -> MoveResult:
        # ``move`` is id-PRESERVING relocation (ADR 0026/0030): it changes an
        # entity's location (``new_parent``) but never its id. Because links are
        # id-anchored (`[[type/id|name]]`) and the id does not change, a move
        # rewrites zero referrers. Re-identifying an entity (changing its id) is a
        # separate future operation — it would have to rewrite both frontmatter
        # refs AND wikilinks, which the removed referrer-rewrite never did.
        schema = self._schema(type_)
        old_path = self._existing_path(type_, id_)
        version.check_precondition(old_path, if_version, force=force)
        old_rel = str(old_path.relative_to(self._vault))
        old_captures = fp.reverse_match(schema.file_pattern, old_rel) or {}
        new_args = {**old_captures, "id": id_, "n": id_}  # id preserved; only the location may change
        if new_parent is not None:
            new_args["parent_path"] = self._resolve_parent_path(new_parent)
        new_path = self._path_for(schema, new_args)

        uri = self._uri(type_, id_)
        is_container = schema.effective_shape() == "container"
        old_descendants: list[str] = (
            [str(p.relative_to(self._vault)) for p in sorted(old_path.parent.rglob("*.md"))] if is_container else []
        )
        self._relocate(schema, old_path, new_path)
        # A move re-resolves the path, so the path-inferred type can change. Rewrite
        # the declared ``type:`` frontmatter to the new path-inferred type so the
        # OKF-readable declaration stays consistent and never trips ``type_mismatch``.
        # Path-inference stays authoritative (read/index derive from the path); this
        # only keeps the stored mirror in sync.
        self._rewrite_declared_type(new_path)
        # A container carries its whole directory (`_relocate` moves the folder), so
        # every descendant's path changed too — naming only the container's own file
        # would leave every child indexed at a path that no longer exists.
        moved: list[str] = [str(p.relative_to(self._vault)) for p in sorted(new_path.parent.rglob("*.md"))] if is_container else []
        self._refresh(removed=[old_rel, *old_descendants], changed=[str(new_path.relative_to(self._vault)), *moved])
        self._publish_change(type_=type_, id_=id_, uri=uri, op="moved", old_uri=uri)
        return MoveResult(
            uri=uri,
            old_path=old_rel,
            new_path=str(new_path.relative_to(self._vault)),
        )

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
        chosen_name, bin_path, media_type, uri, stored_size = self._locate_attachment(type_, id_, name)
        if format_ == "link":
            size = stored_size if stored_size is not None else bin_path.stat().st_size
            link = ResourceLink(uri=uri, name=chosen_name, media_type=media_type, size=size)
            return DownloadResult(filename=bin_path.name, name=chosen_name, media_type=media_type, link=link)
        data = self._bytes_or_refuse(bin_path, uri=uri)
        return DownloadResult(filename=bin_path.name, name=chosen_name, bytes=data, media_type=media_type)

    @verb.read()
    @audited("entity.fetch_resource")
    async def fetch_resource(self, *, uri: str) -> DownloadResult:
        """Resolve a ``kay://attachment/{type}/{id}/{name}`` resource_link to bytes (F1/D2).

        The additive agent-facing retrieval verb (no Claude client auto-fetches a link).
        Reuses download's one code path — ``_locate_attachment`` (parse + select +
        ``resolve_within`` boundary check before any read) + the ``_bytes_or_refuse``
        1 MiB ceiling. Attachment-only (entity markdown stays ``read`` / ``kay://entity``).
        """
        type_, id_, name = att.parse_attachment_uri(uri)
        chosen_name, bin_path, media_type, canonical_uri, _stored_size = self._locate_attachment(type_, id_, name)
        data = self._bytes_or_refuse(bin_path, uri=canonical_uri)
        return DownloadResult(filename=bin_path.name, name=chosen_name, bytes=data, media_type=media_type)

    tools = (read, create, update, delete, move, list_, write_distilled, download, fetch_resource)


__all__ = ["EntityRouter"]
