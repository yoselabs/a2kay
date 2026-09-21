"""``EntityStore`` — a repository over the vault's files.

The vault's ``.md`` file is the only complete copy of an entity. ``graph.duckdb`` is a
partial projection of its frontmatter and ``search.duckdb`` a lossy chunk index; neither
can reconstruct one. So reads split by cost, and this is the half that opens the
document: every read of an entity's content, and every write of any kind.

**What it owns.** Every ``Path``. Pattern resolution, template loading, composition,
atomic writes, the ``if_version`` precondition and its conflict sibling, id minting,
attachment bytes, container-vs-leaf relocation, and the index refresh that follows a
write. Above this module nothing constructs, joins or pattern-matches a path, and
``path`` is a value this returns rather than one a caller supplies.

**What a write looks like.** A caller names the keys it is changing — ``set``, ``unset``,
``body`` — and never assembles a frontmatter mapping. That is not convenience:
``Document.with_frontmatter`` deletes every key it is not handed, along with the comments
attached to them, and four call sites used to have to remember it. Under a patch
interface there is no caller that could forget.

**What crosses out.** An ``Entity``, not a ``Document`` — each layer returns the
abstraction built for its own consumers. The entity carries the author's comments with it
(``core.entity.Frontmatter`` hands ruamel's map through pydantic untouched), so a caller
that writes one back does not silently strip the file; they stop at the MCP wire, where
``EntityRead.frontmatter`` is a plain dict.

**Two adapters, one interface.** :class:`VaultEntityStore` over the filesystem and
:class:`~a2kay.services.entity_store_memory.MemoryEntityStore` for tests, which is what
lets a test about cardinality stop writing markdown.
"""

from __future__ import annotations

import contextlib
from typing import TYPE_CHECKING, Any, Protocol

from pydantic import BaseModel, ConfigDict

from a2kay.core import frontmatter_io, version
from a2kay.core.entity import Entity
from a2kay.core.frontmatter_io import Document
from a2kay.core.typed_errors import ValidationError
from a2kay.core.uri import ref as entity_ref
from a2kay.services.entity_attachments import Attachment, AttachmentStore
from a2kay.services.entity_compose import EntityComposer, now_iso
from a2kay.services.entity_placement import EntityPlacement
from a2kay.services.indexes import IndexSet
from a2kay.services.ontology_store import require_type

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator, Mapping, Sequence
    from contextlib import AbstractAsyncContextManager
    from pathlib import Path

    from a2kay.core.schema import EntityType
    from a2kay.core.uri import EntityURI
    from a2kay.core.write_guard import WriteGuard
    from a2kay.services.graph_store import GraphStore
    from a2kay.services.ontology_store import OntologyStore
    from a2kay.services.search.index import SearchStore
    from a2kay.services.validation import ValidationService

# The body is the entity's one unstructured-content field, and `EntityType.body` already
# holds a POLICY for it (optional | expected | none | derived). A frontmatter field of the
# same name would give one entity two bodies with nothing deciding which is real.
RESERVED_FIELD_NAMES: frozenset[str] = frozenset({"body"})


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
    model_config = ConfigDict(frozen=True)

    entity: Entity
    emitted: list[str] = []


class MoveOutcome(BaseModel):
    model_config = ConfigDict(frozen=True)

    entity: Entity
    old_path: str
    moved: list[str] = []
    removed: list[str] = []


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
        slug: str | None = None,
        parent: str | None = None,
        set: Mapping[str, Any] = {},  # noqa: A002
        body: str | None = None,
        args: Mapping[str, Any] = {},
    ) -> CreateOutcome: ...

    def save(
        self,
        ref: EntityURI,
        *,
        set: Mapping[str, Any] = {},  # noqa: A002
        unset: Sequence[str] = (),
        body: str | None = None,
        if_version: str | None = None,
        force: bool = False,
    ) -> SaveOutcome: ...

    def move(self, ref: EntityURI, *, new_parent: str | None = None, if_version: str | None = None, force: bool = False) -> MoveOutcome: ...

    def remove(self, ref: EntityURI, *, if_version: str | None = None, force: bool = False) -> None: ...

    def write_overlay(self, ref: EntityURI, *, suffix: str, set: Mapping[str, Any] = {}, body: str = "") -> Entity: ...  # noqa: A002

    def attach(
        self,
        ref: EntityURI,
        *,
        file_path: str | None = None,
        data: bytes | None = None,
        name: str | None = None,
        media_type: str | None = None,
        role: str = "supporting",
    ) -> Attachment: ...

    def read_attachment(self, ref: EntityURI, name: str | None) -> AttachmentBytes: ...

    def describe_attachment(self, ref: EntityURI, name: str | None) -> AttachmentRef: ...

    def write(self) -> AbstractAsyncContextManager[None]:
        """One mutating critical section.

        Replaces the per-verb ``@serialized_write`` decorator. The scope is the verb, not
        the call: a ``create`` composes, writes, stores an attachment, emits companions
        and re-indexes, and per-call locking would let another writer land between any
        two of those.
        """
        ...


class VaultEntityStore:
    """:class:`EntityStore` over a real vault directory."""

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
    ) -> None:
        from a2kay.core.write_guard import WriteGuard as _WriteGuard  # noqa: PLC0415 — avoids a core→services cycle at import time

        self._vault = vault_root
        self._ontology = ontology
        self._validation = validation
        self._graph = graph
        self._instance = instance
        self._placement = EntityPlacement(vault_root, ontology, graph)
        self._composer = EntityComposer(vault_root, ontology)
        self._attachments = AttachmentStore(vault_root)
        # The derived read models, refreshed as one. A write names the paths it touched;
        # which models exist is decided here, once.
        self._indexes = IndexSet.of(vault_root, ontology, graph, search)
        # One process-global guard serializes writes at the single DuckDB handle
        # (ADR-0029 / job-spoke). Standalone construction gets its own — there is no
        # cross-router concurrency then.
        self._guard = write_guard or _WriteGuard()

    # --- the critical section ---------------------------------------------

    def write(self) -> AbstractAsyncContextManager[None]:
        return self._write_scope()

    @contextlib.asynccontextmanager
    async def _write_scope(self) -> AsyncGenerator[None]:
        async with self._guard:
            yield

    # --- reads ------------------------------------------------------------

    def _schema(self, type_: str) -> EntityType:
        return require_type(self._ontology.schemas, type_)

    def _read(self, ref: EntityURI) -> tuple[Path, Document]:
        path = self._placement.existing_path(ref.type, ref.id)
        return path, frontmatter_io.read(path)

    def _entity(self, ref: EntityURI, path: Path, doc: Document) -> Entity:
        return Entity(
            type=ref.type,
            id=ref.id,
            uri=str(ref),
            path=self._placement.rel(path),
            version=version.compute_version(doc),
            frontmatter=doc.frontmatter,
            body=doc.body,
        )

    def get(self, ref: EntityURI) -> Entity:
        path, doc = self._read(ref)
        return self._entity(ref, path, doc)

    def exists(self, ref: EntityURI) -> bool:
        from a2kay.core.typed_errors import NotFoundError  # noqa: PLC0415

        try:
            self._placement.existing_path(ref.type, ref.id)
        except NotFoundError:
            return False
        return True

    # --- writes -----------------------------------------------------------

    def create(
        self,
        type_: str,
        *,
        id_: str | None = None,
        slug: str | None = None,
        parent: str | None = None,
        set: Mapping[str, Any] = {},  # noqa: A002
        body: str | None = None,
        args: Mapping[str, Any] = {},
    ) -> CreateOutcome:
        schema = self._schema(type_)
        # Auto-mint (lean-mcp-surface D-2) when no id is supplied and the pattern has an
        # {id}/{n} slot. Inside the write scope, so no reservation is needed.
        minted = id_
        if minted is None and self._placement.mints_numeric_id(schema):
            minted = self._placement.mint_id(type_)
        resolved_id = minted or slug
        if not resolved_id:
            msg = "create requires id or slug"
            raise ValidationError(msg)
        extra = dict(args)
        resolve_args = self._placement.build_args(schema, id_=minted, slug=slug, parent=parent, extra=extra)
        path = self._placement.path_for(schema, resolve_args)
        ref = entity_ref(type_, resolved_id)
        # An id collision is by (type, id) — independent of slug, which may differ. Both
        # halves matter: the path catches a file the index has never seen, the node
        # catches an entity whose file the pattern would place elsewhere.
        if path.exists() or self._graph.get_node(str(ref)) is not None:
            msg = f"id_exists: {type_}/{resolved_id}"
            raise ValidationError(msg, details={"reason": "id_exists"})

        effective_parent = parent or extra.get("parent") or set.get("parent")
        doc = self._composer.compose(
            schema,
            type_=type_,
            id_=resolved_id,
            frontmatter=dict(set),
            body=body,
            # The verb's own params reach the template too: a caller passing `parent=`
            # never repeats it in `set`, so `parent: "{{ parent }}"` had nothing to
            # resolve against.
            params={"parent": effective_parent},
        )
        self._validate_or_raise(type_, doc)
        frontmatter_io.write(path, doc)
        emitted = self._emit_companions(schema, parent_dir=path.parent)
        # Every file this wrote, not just the one it was asked for: `apply` takes a
        # COMPLETE statement of what moved, and a companion left out of it is a file on
        # disk that no index knows about.
        self._indexes.apply(changed=[self._placement.rel(path), *emitted])
        return CreateOutcome(entity=self._entity(ref, path, frontmatter_io.read(path)), emitted=emitted)

    def save(
        self,
        ref: EntityURI,
        *,
        set: Mapping[str, Any] = {},  # noqa: A002
        unset: Sequence[str] = (),
        body: str | None = None,
        if_version: str | None = None,
        force: bool = False,
    ) -> SaveOutcome:
        path = self._placement.existing_path(ref.type, ref.id)
        dropped = frozenset(unset)

        def patch(current: Document, *, stamp: bool) -> Document:
            fm = {k: v for k, v in current.frontmatter.items() if k not in dropped}
            fm.update(set)
            if stamp:
                # System-managed timestamp (entity-crud): bump `updated`, preserve
                # `created`. Applied only once the patch is known to change something —
                # stamping first would make every rewrite differ from itself and no
                # write could ever be recognized as a no-op.
                fm["updated"] = now_iso()
            return current.with_frontmatter(fm, body=body)

        # The no-op probe, and it has to read the version BEFORE patching: `merge_into`
        # (what `with_frontmatter` calls) merges into the base map IN PLACE, so patching
        # the document we are comparing against would leave it equal to itself and every
        # write would report that it changed nothing.
        current = frontmatter_io.read(path)
        before = version.compute_version(current)
        if version.compute_version(patch(current, stamp=False)) == before:
            return SaveOutcome(entity=self._entity(ref, path, frontmatter_io.read(path)), changed=False)

        def merge(doc: Document) -> Document:
            merged = patch(doc, stamp=True)
            self._validate_or_raise(ref.type, merged)
            return merged

        outcome = version.write_with_precondition(
            path,
            merge=merge,
            if_version=if_version,
            force=force,
            who=self._instance,
            when_iso=now_iso(),
        )
        self._indexes.apply(changed=[self._placement.rel(path)])
        entity = self._entity(ref, path, frontmatter_io.read(path)).model_copy(update={"version": outcome.version})
        return SaveOutcome(entity=entity, changed=True)

    def move(self, ref: EntityURI, *, new_parent: str | None = None, if_version: str | None = None, force: bool = False) -> MoveOutcome:
        schema = self._schema(ref.type)
        old_path = self._placement.existing_path(ref.type, ref.id)
        version.check_precondition(old_path, if_version, force=force)
        old_rel = self._placement.rel(old_path)
        from a2kay.core import file_pattern as fp  # noqa: PLC0415 — placement detail, not an interface

        old_captures = fp.reverse_match(schema.file_pattern, old_rel) or {}
        new_args = {**old_captures, "id": ref.id, "n": ref.id}  # id preserved; only the location may change
        if new_parent is not None:
            new_args["parent_path"] = self._placement.resolve_parent_path(new_parent)
        new_path = self._placement.path_for(schema, new_args)

        is_container = schema.effective_shape() == "container"
        old_descendants = [self._placement.rel(p) for p in sorted(old_path.parent.rglob("*.md"))] if is_container else []
        self._placement.relocate(schema, old_path, new_path)
        self._rewrite_declared_type(new_path)
        # A container carries its whole directory, so every descendant's path changed
        # too — naming only the container's own file would leave every child indexed at
        # a path that no longer exists.
        moved = [self._placement.rel(p) for p in sorted(new_path.parent.rglob("*.md"))] if is_container else []
        removed = [old_rel, *old_descendants]
        self._indexes.apply(removed=removed, changed=[self._placement.rel(new_path), *moved])
        return MoveOutcome(
            entity=self._entity(ref, new_path, frontmatter_io.read(new_path)),
            old_path=old_rel,
            moved=moved,
            removed=removed,
        )

    def remove(self, ref: EntityURI, *, if_version: str | None = None, force: bool = False) -> None:
        path = self._placement.existing_path(ref.type, ref.id)
        version.check_precondition(path, if_version, force=force)
        rel = self._placement.rel(path)
        path.unlink()
        self._indexes.apply(removed=[rel])

    def write_overlay(self, ref: EntityURI, *, suffix: str, set: Mapping[str, Any] = {}, body: str = "") -> Entity:  # noqa: A002
        """Write a derived sibling of an entity — the ``*.distilled.md`` overlay.

        Anchored on an existing entity (missing → ``not_found``) and written at its stem
        plus ``suffix``, so it can only append and never clobber the kernel. Deliberately
        refreshes no index: overlays are indexer-skipped, and a derived write must never
        reach the trigger bus or a regen job could re-fire on its own output.
        """
        anchor = self._placement.existing_path(ref.type, ref.id)
        overlay = anchor.with_name(anchor.stem + suffix)
        doc = Document(frontmatter=dict(set), body=body)
        frontmatter_io.write(overlay, doc)
        return Entity(
            type=ref.type,
            id=ref.id,
            uri=str(ref),
            path=self._placement.rel(overlay),
            version=version.compute_version(doc),
            frontmatter=doc.frontmatter,
            body=doc.body,
        )

    # --- attachments ------------------------------------------------------

    def attach(
        self,
        ref: EntityURI,
        *,
        file_path: str | None = None,
        data: bytes | None = None,
        name: str | None = None,
        media_type: str | None = None,
        role: str = "supporting",
    ) -> Attachment:
        path = self._placement.existing_path(ref.type, ref.id)
        if data is None:
            if file_path is None:
                msg = "attach requires file_path or data"
                raise ValidationError(msg)
            data, default_name = self._attachments.read_ingest_file(file_path)
            name = name or default_name
        if name is None:
            msg = "attach requires a name when bytes are supplied directly"
            raise ValidationError(msg)
        entry = self._attachments.store(path, file=data, attachment_name=name, media_type=media_type, role=role)
        doc = frontmatter_io.read(path)
        entries = self._attachments.record(doc.frontmatter.get("attachments"), entry)
        frontmatter_io.write(path, doc.with_frontmatter({**doc.frontmatter, "attachments": entries}))
        self._mark_pending_if_projecting(path, self._schema(ref.type), attachment_role=role)
        self._indexes.apply(changed=[self._placement.rel(path)])
        return entry

    def describe_attachment(self, ref: EntityURI, name: str | None) -> AttachmentRef:
        path, doc = self._read(ref)
        chosen, bin_path, media_type, uri, stored = self._attachments.locate(ref.type, ref.id, doc, path, name)
        return AttachmentRef(
            name=chosen,
            media_type=media_type,
            uri=uri,
            filename=bin_path.name,
            size=stored if stored is not None else bin_path.stat().st_size,
        )

    def read_attachment(self, ref: EntityURI, name: str | None) -> AttachmentBytes:
        path, doc = self._read(ref)
        chosen, bin_path, media_type, uri, _stored = self._attachments.locate(ref.type, ref.id, doc, path, name)
        payload = self._attachments.bytes_or_refuse(bin_path, uri=uri)
        return AttachmentBytes(name=chosen, media_type=media_type, uri=uri, filename=bin_path.name, data=payload, size=len(payload))

    # --- internals --------------------------------------------------------

    def _validate_or_raise(self, type_: str, doc: Document) -> None:
        result = self._validation.validate_entity(Entity.from_document(type_, doc))
        if result.is_block:
            reason = result.errors[0].reason if result.errors else "validation_block"
            raise ValidationError(f"{result.errors[0].check}:{reason}" if result.errors else reason, details={"reason": reason})

    def _emit_companions(self, schema: EntityType, *, parent_dir: Path) -> list[str]:
        """Create derived + declared companions (depth-1 cap, ADR 0012 / 0027)."""
        emitted: list[str] = []
        parent_path_rel = str(parent_dir.relative_to(self._vault))
        for companion_type in self._composer.companion_types(schema):
            comp_schema = self._ontology.schemas.get(companion_type)
            if comp_schema is None:
                continue
            comp_path = self._placement.path_for(
                comp_schema,
                {"parent_path": parent_path_rel, "id": parent_dir.name, "slug": parent_dir.name},
            )
            if comp_path.exists():
                continue
            comp_doc = self._composer.compose(comp_schema, type_=companion_type, id_=parent_dir.name, frontmatter={}, body=None, params={})
            frontmatter_io.write(comp_path, comp_doc)
            emitted.append(self._placement.rel(comp_path))
        return emitted

    def _rewrite_declared_type(self, new_path: Path) -> None:
        """Rewrite the declared ``type:`` frontmatter to the new path-inferred type.

        Called after a ``move`` re-resolves the path (the type may change). The path
        stays authoritative (``file_pattern.identify_type`` derives the type for
        read/index); this only keeps the OKF-readable declared mirror in sync, so a later
        validation pass never trips ``type_mismatch``. A no-op when the path resolves to
        no registered type or the stored value already agrees.
        """
        from a2kay.core import file_pattern as fp  # noqa: PLC0415 — placement detail, not an interface

        if not new_path.is_file():
            return
        rel = self._placement.rel(new_path)
        try:
            doc = frontmatter_io.read(new_path)
        except frontmatter_io.FrontmatterError:
            return
        # Infer purely from the PATH: drop the stored `type` hint so a stale declaration
        # cannot bias identification back onto its own value (path wins).
        fm_without_hint = {k: v for k, v in doc.frontmatter.items() if k != "type"}
        identified = fp.identify_type(rel, fm_without_hint, self._ontology.schemas)
        if identified is None or doc.frontmatter.get("type") == identified[0]:
            return
        frontmatter_io.write(new_path, doc.with_frontmatter({**doc.frontmatter, "type": identified[0]}))

    def _mark_pending_if_projecting(self, path: Path, schema: EntityType, *, attachment_role: str) -> None:
        """Set ``projection_status: pending`` when a NEW source attachment lands on a
        projecting kind (attachment-projection D-3).

        Fires only when the kind declares ``projection`` AND the just-stored attachment
        carries the declared ``source_role`` — so a supporting sidecar never marks
        pending, and a non-projecting kind is untouched. NO conversion runs inline (that
        is the RCE/latency this removed); the projection job fills the body
        asynchronously. Idempotent: re-storing a source attachment simply re-marks
        pending, which the idempotent projection safely re-derives.
        """
        if schema.projection is None or attachment_role != schema.projection.source_role:
            return
        doc = frontmatter_io.read(path)
        if doc.frontmatter.get("projection_status") == "pending":
            return
        frontmatter_io.write(path, doc.with_frontmatter({**doc.frontmatter, "projection_status": "pending"}))


__all__ = [
    "RESERVED_FIELD_NAMES",
    "AttachmentBytes",
    "AttachmentRef",
    "CreateOutcome",
    "EntityStore",
    "MoveOutcome",
    "SaveOutcome",
    "VaultEntityStore",
]
