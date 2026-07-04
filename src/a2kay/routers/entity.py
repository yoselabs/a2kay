"""EntityRouter — the single write path into the vault.

Generic CRUD over any registered kind, keyed by ``(kind, id)``. Every write:

1. resolves the storage path through ``core.file_pattern`` (ADR 0012 D8),
2. runs ``ValidationService`` (warn-default; block raises ``ValidationError``),
3. writes atomically through ``core.frontmatter_io`` (optionally guarded by an
   ``if_version`` precondition — ADR 0020),
4. re-indexes the vault so backlinks + pending references stay consistent,
5. is audited via the ``@audited`` decorator (ADR 0011).

v0.1 re-indexes the whole vault after each write. That is idempotent and
correct; incremental single-entity indexing is a backlog optimization (the
FS-watcher work) and not needed at personal-vault scale.
"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any

import a2kit
from a2kit.packages.formatter.response import Page
from pydantic import BaseModel

from a2kay import conversion
from a2kay.core import attachments as att
from a2kay.core import file_pattern as fp
from a2kay.core import frontmatter_io, version
from a2kay.core.audit_middleware import audited
from a2kay.core.events import ChangeEvent, ChangeEventBus, ChangeOp
from a2kay.core.frontmatter_io import Document
from a2kay.core.schema import field_value, label_field
from a2kay.core.typed_errors import NotFoundError, UploadModeError, ValidationError
from a2kay.core.write_guard import WriteGuard, serialized_write
from a2kay.routers._entity_attachments import AttachmentHelpers
from a2kay.routers._entity_helpers import EntityHelpers, now_iso
from a2kay.routers.responses import (
    ConvertResult,
    CreateResult,
    DeleteResult,
    DownloadResult,
    EntityRead,
    MoveResult,
    UploadResult,
    WriteResult,
)

if TYPE_CHECKING:
    from a2kay.core.schema import KindSchema
    from a2kay.services.graph_store import GraphStore
    from a2kay.services.ontology_store import OntologyStore
    from a2kay.services.search.index import SearchStore
    from a2kay.services.validation import ValidationService


class EntitySummary(BaseModel):
    """Scalar row for ``entity.list`` — opts items into page-tsv encoding."""

    uri: str
    kind: str
    id: str
    title: str | None = None
    path: str


# CLI-only surface (lean-mcp-surface D-4). ``surfaces=("cli",)`` mounts a verb on
# the CLI ONLY — off the MCP agent surface AND off the HTTP API. The verb + its
# behavior stay; only its MCP visibility is removed (internal callers unaffected).
_CLI: tuple[str, ...] = ("cli",)

# CLI + internal-spoke surface. Demoted off the agent MCP surface (the lean-surface
# freeze pins MCP only), but kept on the HTTP ``api`` surface so in-process loopback
# jobs (a2kay-job-loopback / ADR-0029) can invoke it over the internal UDS spoke —
# the loopback ctx calls the canonical verb, not the Python method, and a2kit only
# mounts LISTED-on-api verbs on that spoke (no hidden-route mode yet). This keeps the
# job transport working without re-exposing the verb to agents.
_SPOKE: tuple[str, ...] = ("cli", "api")


class EntityRouter(AttachmentHelpers, EntityHelpers, a2kit.Router):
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
    ) -> None:
        super().__init__()
        self._vault = vault_root
        self._ontology = ontology
        self._validation = validation
        self._graph = graph
        self._instance = instance
        self._search = search
        # One process-global guard shared across routers serializes writes at the
        # single DuckDB handle (ADR-0029 / job-spoke). Standalone construction
        # (unit tests) gets its own guard — there is no cross-router concurrency.
        self._write_guard = write_guard or WriteGuard()
        # Post-commit change bus (change-events). Optional like search: a write
        # publishes a ChangeEvent after it commits, and the in-serve dispatcher
        # subscribes. No bus (CLI / unit tests) → publishing is a no-op.
        self._events = events
        self.audit = None  # set by app wiring if audit is enabled

    def _publish_change(self, *, kind: str, entity_id: str, uri: str, op: ChangeOp, old_uri: str | None = None) -> None:
        """Publish a post-commit ChangeEvent (no-op when no bus is wired)."""
        if self._events is None:
            return
        self._events.publish(
            ChangeEvent(kind=kind, id=entity_id, uri=uri, op=op, instance=self._instance, at=datetime.now(UTC), old_uri=old_uri)
        )

    def _search_update(self, *, changed: list[str] | None = None, removed: list[str] | None = None) -> None:
        """Keep the search index fresh on a2kay's own writes (ADR 0023 / a2kay-container).

        No-op when no SearchStore is wired (e.g. unit tests) or before the index
        is built (the file is on disk; the lazy/full build picks it up)."""
        if self._search is None:
            return
        for rel in removed or []:
            self._search.remove_file(rel)
        for rel in changed or []:
            self._search.update_file(self._vault, rel, self._ontology.schemas)

    # --- reads ------------------------------------------------------------

    @a2kit.read()
    @audited("entity.read")
    async def read(self, *, kind: str, id: str) -> EntityRead:
        path = self._existing_path(kind, id)
        doc = frontmatter_io.read(path)
        uri = self._uri(kind, id)
        return EntityRead(
            uri=uri,
            kind=kind,
            id=id,
            path=str(path.relative_to(self._vault)),
            frontmatter=doc.frontmatter,
            body=doc.body,
            version=version.compute_version(doc),
            backlinks=[e.source_uri for e in self._graph.backlinks(uri)],
            outgoing=[e.target_uri for e in self._graph.outgoing(uri) if e.target_uri],
        )

    @a2kit.read(surfaces=_SPOKE)
    @audited("entity.list")
    async def list_(self, *, kind: str, limit: int = 50, cursor: str | None = None) -> Page[EntitySummary]:
        schema = self._schema(kind)
        matches = sorted(
            (p for p in self._vault.rglob("*.md") if fp.reverse_match(schema.file_pattern, str(p.relative_to(self._vault))) is not None),
            key=str,
        )
        start = int(cursor) if cursor else 0
        window = matches[start : start + limit]
        lf = label_field(schema)
        items: list[EntitySummary] = []
        for p in window:
            doc = frontmatter_io.read(p)
            entity_id = str(doc.frontmatter.get("id") or p.stem)
            title = field_value(doc.frontmatter, lf) if lf is not None else doc.frontmatter.get("title")
            items.append(
                EntitySummary(
                    uri=self._uri(kind, entity_id),
                    kind=kind,
                    id=entity_id,
                    title=str(title) if title is not None else None,
                    path=str(p.relative_to(self._vault)),
                ),
            )
        next_cursor = str(start + limit) if start + limit < len(matches) else None
        return Page(items=items, next_cursor=next_cursor)

    def _has_numeric_id_placeholder(self, schema: KindSchema) -> bool:
        """True when the kind's file_pattern carries an ``{id}`` or ``{n}`` slot.

        Only such kinds auto-mint (lean-mcp-surface D-2); the minted value is a
        vault-global numeric ordinal. A slug-only kind (e.g. ``Notes/{slug}.md``)
        has no ``{id}``/``{n}`` placeholder and keeps requiring a slug. Width is
        independent: ``{id}`` mints ``str(n)``, ``{id:04}`` mints a zero-padded id.
        """
        return bool({"id", "n"} & set(fp.placeholders(schema.file_pattern)))

    def _mint_id(self, schema: KindSchema) -> str:
        """Mint the next vault-global id for a numeric kind (folds the old ``next_id``).

        ``max(existing numeric id/n for this kind across the whole vault) + 1``,
        formatted to the placeholder width. Ids are vault-global, never per-parent
        (§7 item 8). Called only inside the ``@serialized_write`` guard, so no
        reservation is needed and concurrent creates cannot collide.
        """
        width = self._numeric_width(schema)
        highest = 0
        for p in self._vault.rglob("*.md"):
            rel = str(p.relative_to(self._vault))
            captures = fp.reverse_match(schema.file_pattern, rel)
            if captures is None:
                continue
            raw = captures.get("id") or captures.get("n")
            if raw and raw.isdigit():
                highest = max(highest, int(raw))
        nxt = highest + 1
        return format(nxt, f"0{width}d") if width else str(nxt)

    # --- writes -----------------------------------------------------------

    @a2kit.write()
    @audited("entity.create")
    @serialized_write
    async def create(
        self,
        *,
        kind: str,
        id: str | None = None,
        slug: str | None = None,
        parent: str | None = None,
        frontmatter: dict[str, Any] | None = None,
        body: str | None = None,
        args: dict[str, Any] | None = None,
        file: bytes | None = None,
        attachment_name: str | None = None,
        attachment_media_type: str | None = None,
        attachment_role: str = "supporting",
    ) -> CreateResult:
        schema = self._schema(kind)
        # Auto-mint (lean-mcp-surface D-2): when no id is supplied and the kind's
        # file_pattern has an {id}/{n} placeholder, mint the next vault-global id
        # here — inside @serialized_write, so no reservation is needed and concurrent
        # creates cannot collide. A slug may still accompany it (it fills {slug}).
        # Slug-only kinds (no {id}/{n}) are never minted and still require a slug
        # (the error below).
        minted_id = id
        if minted_id is None and self._has_numeric_id_placeholder(schema):
            minted_id = self._mint_id(schema)
        entity_id = minted_id or slug
        if not entity_id:
            raise ValidationError("create requires id or slug")
        effective_parent = parent or (args or {}).get("parent") or (frontmatter or {}).get("parent")
        self._check_composition_or_raise(child_kind=kind, parent_ref=effective_parent)
        resolve_args = self._build_args(schema, id=minted_id, slug=slug, parent=parent, extra=args)
        path = self._path_for(schema, resolve_args)
        # An id collision is by (kind, id) — independent of slug, which may differ.
        if path.exists() or self._graph.get_node(self._uri(kind, entity_id)) is not None:
            raise ValidationError(f"id_exists: {kind}/{entity_id}", details={"reason": "id_exists"})

        self._require_attachment_name(file=file, attachment_name=attachment_name)
        doc = self._compose_document(schema, kind=kind, entity_id=entity_id, frontmatter=frontmatter, body=body)
        self._validate_or_raise(kind, doc)
        frontmatter_io.write(path, doc)
        if file is not None and attachment_name is not None:
            self._attach(path, file=file, attachment_name=attachment_name, media_type=attachment_media_type, role=attachment_role)

        emitted = self._emit_companions(schema, parent_dir=path.parent)
        self._reindex()
        self._search_update(changed=[str(path.relative_to(self._vault))])
        uri = self._uri(kind, entity_id)
        self._publish_change(kind=kind, entity_id=entity_id, uri=uri, op="created")
        return CreateResult(
            uri=uri,
            id=entity_id,
            # Recompute from disk so the returned version reflects any attachment
            # frontmatter appended after the initial write.
            path=str(path.relative_to(self._vault)),
            version=version.version_of_file(path),
            emitted=emitted,
        )

    @a2kit.write()
    @audited("entity.update")
    @serialized_write
    async def update(
        self,
        *,
        kind: str,
        id: str,
        frontmatter: dict[str, Any] | None = None,
        body: str | None = None,
        if_version: str | None = None,
        force: bool = False,
        file: bytes | None = None,
        attachment_name: str | None = None,
        attachment_media_type: str | None = None,
        attachment_role: str = "supporting",
    ) -> WriteResult:
        self._require_attachment_name(file=file, attachment_name=attachment_name)
        path = self._existing_path(kind, id)

        # Editing a source stub's body is warn-class: the binary remains truth.
        warnings: list[str] = []
        existing_fm = frontmatter_io.read(path).frontmatter
        if body is not None and existing_fm.get("attachment_role") == "source":
            warnings.append("source_stub_body_edited")

        def merge(current: Document) -> Document:
            new_fm = {**current.frontmatter, **(frontmatter or {})}
            new_body = current.body if body is None else body
            merged = Document(frontmatter=new_fm, body=new_body)
            self._validate_or_raise(kind, merged)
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
        if file is not None and attachment_name is not None:
            self._attach(path, file=file, attachment_name=attachment_name, media_type=attachment_media_type, role=attachment_role)
            result_version = version.version_of_file(path)
        self._reindex()
        self._search_update(changed=[str(path.relative_to(self._vault))])
        uri = self._uri(kind, id)
        self._publish_change(kind=kind, entity_id=id, uri=uri, op="updated")
        return WriteResult(uri=uri, path=str(path.relative_to(self._vault)), version=result_version, warnings=warnings)

    @a2kit.write(surfaces=_SPOKE)
    @audited("entity.write_distilled")
    @serialized_write
    async def write_distilled(
        self,
        *,
        kind: str,
        id: str,
        body: str,
        frontmatter: dict[str, Any] | None = None,
    ) -> WriteResult:
        """Write an entity's ``*.distilled.md`` overlay sibling (distilled-overlay).

        The overlay is a regen target (ADR 0016), not an entity: it is anchored on
        an existing entity (missing → ``not_found``) and written at the entity
        file's stem plus ``.distilled.md`` (e.g. ``me.md`` → ``me.distilled.md``),
        so it can only ever append the suffix and never clobber the kernel.

        Deliberately diverges from the create/update post-commit shape: overlays
        are indexer-skipped, so this does NOT re-index, does NOT touch search, and
        does NOT publish a ChangeEvent (a distilled write must never reach the
        trigger bus, or a regen job could re-fire on its own output). Still
        ``@audited`` (accountability) and ``@serialized_write`` (single-writer).
        """
        anchor = self._existing_path(kind, id)
        overlay = anchor.with_name(anchor.stem + ".distilled.md")
        doc = Document(frontmatter=frontmatter or {}, body=body)
        frontmatter_io.write(overlay, doc)
        return WriteResult(
            uri=self._uri(kind, id),
            path=str(overlay.relative_to(self._vault)),
            version=version.compute_version(doc),
            warnings=[],
        )

    @a2kit.write()
    @audited("entity.delete")
    @serialized_write
    async def delete(self, *, kind: str, id: str, if_version: str | None = None, force: bool = False) -> DeleteResult:
        path = self._existing_path(kind, id)
        uri = self._uri(kind, id)

        required_referrers = self._required_referrers(uri)
        if required_referrers and not force:
            raise ValidationError(
                f"referenced_required: {kind}/{id}",
                details={"reason": "referenced_required", "referrers": required_referrers},
            )
        if if_version is not None and not force:
            current = version.version_of_file(path)
            if current != if_version:
                raise ValidationError(
                    f"version_mismatch on delete {kind}/{id}",
                    details={"reason": "version_conflict", "expected": if_version, "actual": current},
                )
        rel = str(path.relative_to(self._vault))
        path.unlink()
        self._reindex()
        self._search_update(removed=[rel])
        self._publish_change(kind=kind, entity_id=id, uri=uri, op="deleted")
        return DeleteResult(deleted=uri, dangling_referrers=required_referrers)

    @a2kit.write()
    @audited("entity.move")
    @serialized_write
    async def move(
        self,
        *,
        kind: str,
        id: str,
        new_parent: str | None = None,
        if_version: str | None = None,
        force: bool = False,
    ) -> MoveResult:
        # ``move`` is id-PRESERVING relocation (ADR 0026/0030): it changes an
        # entity's location (``new_parent``) but never its id. Because links are
        # id-anchored (`[[kind/id|name]]`) and the id does not change, a move
        # rewrites zero referrers. Re-identifying an entity (changing its id) is a
        # separate future operation — it would have to rewrite both frontmatter
        # refs AND wikilinks, which the removed referrer-rewrite never did.
        schema = self._schema(kind)
        old_path = self._existing_path(kind, id)
        if if_version is not None and not force:
            current = version.version_of_file(old_path)
            if current != if_version:
                raise ValidationError(
                    f"version_mismatch on move {kind}/{id}",
                    details={"reason": "version_conflict", "expected": if_version, "actual": current},
                )
        old_rel = str(old_path.relative_to(self._vault))
        old_captures = fp.reverse_match(schema.file_pattern, old_rel) or {}
        new_args = {**old_captures, "id": id, "n": id}  # id preserved; only the location may change
        if new_parent is not None:
            new_args["parent_path"] = self._resolve_parent_path(new_parent)
        new_path = self._path_for(schema, new_args)

        uri = self._uri(kind, id)
        self._relocate(old_path, new_path)
        self._reindex()
        self._search_update(removed=[old_rel], changed=[str(new_path.relative_to(self._vault))])
        self._publish_change(kind=kind, entity_id=id, uri=uri, op="moved", old_uri=uri)
        return MoveResult(
            uri=uri,
            old_path=old_rel,
            new_path=str(new_path.relative_to(self._vault)),
        )

    @a2kit.write(surfaces=_CLI)
    @audited("entity.convert")
    @serialized_write
    async def convert(self, *, kind: str, id: str, new_kind: str, if_version: str | None = None, force: bool = False) -> ConvertResult:
        schema = self._schema(kind)
        if new_kind not in schema.allowed_conversions:
            raise ValidationError(
                f"conversion_not_allowed: {kind} -> {new_kind}",
                details={"reason": "conversion_not_allowed"},
            )
        old_path = self._existing_path(kind, id)
        doc = frontmatter_io.read(old_path)
        if if_version is not None and not force:
            current = version.compute_version(doc)
            if current != if_version:
                raise ValidationError(
                    f"version_mismatch on convert {kind}/{id}",
                    details={"reason": "version_conflict", "expected": if_version, "actual": current},
                )
        target_schema = self._schema(new_kind)
        # Childless guard (shape-and-convert, D-3): a container→leaf downgrade must
        # not orphan children. Reindex synchronously (source still in place) and
        # query the graph for this node's children BEFORE any write/relocate. No
        # `force` bypass — orphaning children is a data-integrity break.
        if schema.effective_shape() == "container" and target_schema.effective_shape() == "leaf":
            self._reindex()
            children = [n.uri for n in self._graph.contains(self._uri(kind, id))]
            if children:
                raise ValidationError(
                    f"downgrade_not_childless: {kind}/{id} still has {len(children)} child(ren)",
                    details={"reason": "downgrade_not_childless", "children": children},
                )
        # Preserve the source's slug across the crossing (fall back to id), so a
        # container ``1-b/README.md`` downgrades to a leaf ``1-b.md``, not ``1-1.md``.
        old_captures = fp.reverse_match(schema.file_pattern, str(old_path.relative_to(self._vault))) or {}
        preserved_slug = old_captures.get("slug") or id
        new_args = self._build_args(target_schema, id=id, slug=preserved_slug)
        new_path = self._path_for(target_schema, new_args)
        new_doc = Document(frontmatter={**doc.frontmatter, "kind": new_kind}, body=doc.body)
        new_path.parent.mkdir(parents=True, exist_ok=True)
        frontmatter_io.write(new_path, new_doc)
        old_rel = str(old_path.relative_to(self._vault))
        if new_path != old_path:
            old_path.unlink()
        self._reindex()
        self._search_update(removed=[old_rel], changed=[str(new_path.relative_to(self._vault))])
        return ConvertResult(
            uri=self._uri(new_kind, id),
            path=str(new_path.relative_to(self._vault)),
            version=version.compute_version(new_doc),
        )

    # --- attachments (ADR 0022 / attachment-pipeline) ---------------------

    @a2kit.write(surfaces=_CLI)
    @audited("entity.upload", redact=("file",))
    @serialized_write
    async def upload(
        self,
        *,
        parent_kind: str,
        parent_id: str,
        filename: str | None = None,
        attachment_role: str = "source",
        file: bytes | None = None,
        path: str | None = None,
    ) -> UploadResult:
        """Store a binary + create its paired stub, then convert (ADR 0021/0022).

        Dual-mode: inline ``file`` bytes XOR a local ``path`` the server reads
        directly. Both or neither is an ``input`` error. Path mode copies the
        original (never moves it).
        """
        if (file is None) == (path is None):
            raise UploadModeError("supply exactly one of `file` or `path`", details={"reason": "upload_mode_ambiguous"})

        parent_dir = self._existing_path(parent_kind, parent_id).parent
        if path is not None:
            src = Path(path)
            if not src.is_file():
                raise NotFoundError(f"upload path not found: {path}")
            data = src.read_bytes()
            name = filename or src.name
        else:
            data = file or b""
            if not filename:
                raise ValidationError("filename is required for inline uploads")
            name = filename

        is_source = attachment_role == "source"
        bin_dir = parent_dir / ("raw" if is_source else "artifacts")
        stub_dir = parent_dir / ("raw-md" if is_source else "artifacts-md")
        bin_dir.mkdir(parents=True, exist_ok=True)
        bin_path = bin_dir / name
        bin_path.write_bytes(data)

        result = conversion.convert(bin_path)
        stub_kind = "raw_signal" if is_source else "artifact"
        rel_attachment = f"../{bin_dir.name}/{name}"
        stub_fm: dict[str, Any] = {
            "kind": stub_kind,
            "id": Path(name).stem,
            "attachment": rel_attachment,
            "attachment_role": attachment_role,
            "parent": parent_id,
            "conversion": {
                "engine": result.engine,
                "fidelity": result.fidelity,
                "lost": result.lost,
                "warnings": result.warnings,
                "converted_at": now_iso(),
            },
        }
        stub_path = stub_dir / f"{Path(name).stem}.md"
        stub_path.parent.mkdir(parents=True, exist_ok=True)
        frontmatter_io.write(stub_path, Document(frontmatter=stub_fm, body=conversion.render_stub_body(result)))
        self._reindex()
        self._search_update(changed=[str(stub_path.relative_to(self._vault))])
        return UploadResult(
            attachment=str(bin_path.relative_to(self._vault)),
            stub=str(stub_path.relative_to(self._vault)),
            kind=stub_kind,
            fidelity=result.fidelity,
            engine=result.engine,
        )

    @a2kit.read()
    @audited("entity.download")
    async def download(self, *, kind: str, id: str, name: str | None = None, format: str = "bytes") -> DownloadResult:
        """Return an attachment of ``(kind, id)``, node-scoped and vault-confined.

        With ``name`` returns that attachment; without, the sole attachment, else
        ``ambiguous_attachment``. Resolves through the new ``attachments`` list and
        falls back to the legacy single ``attachment`` field for old upload stubs.
        The resolved path is ``resolve_within``-checked against the vault root
        BEFORE any read, so a ``..``-bearing or absolute reference is refused with
        ``attachment_out_of_bounds`` (closing the traversal). ``format="bytes"``
        returns the bytes; ``format="link"`` is reserved (``not_implemented``).
        """
        if format == "link":
            return DownloadResult(filename=name or "", name=name or "", not_implemented=True)
        if format != "bytes":
            raise ValidationError(f"unknown download format: {format!r}", details={"reason": "invalid_format"})

        path = self._existing_path(kind, id)
        doc = frontmatter_io.read(path)
        chosen_name, ref, media_type = self._select_attachment(kind, id, doc, path, name)
        bin_path = att.resolve_within(self._vault, ref)
        if not bin_path.is_file():
            raise NotFoundError(f"attachment binary missing: {ref}")
        return DownloadResult(filename=bin_path.name, name=chosen_name, bytes=bin_path.read_bytes(), media_type=media_type)

    tools = (read, create, update, delete, move, list_, write_distilled, convert, upload, download)


__all__ = ["EntityRouter"]
