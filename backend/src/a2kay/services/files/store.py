"""``VaultEntityStore`` — the entity store over the vault's markdown files.

The file storage's adapter of :class:`~a2kay.services.entity.store.EntityStore`: every
``Path``, pattern resolution, template loading, composition, atomic writes, the
``if_version`` precondition, id minting, attachment bytes and relocation live here or
in this package, and nowhere above it (ADR 0036).
"""

from __future__ import annotations

import contextlib
import copy
import functools
import shutil
from datetime import UTC, datetime
from typing import TYPE_CHECKING, cast

from a2kay.core import version
from a2kay.core.entity import AttachmentEntry, AttachmentProjection, Entity, attachment_entries, moved_stamp, parse_timestamp
from a2kay.core.files import frontmatter_io
from a2kay.core.files.document import Document
from a2kay.core.ids import id_problem
from a2kay.core.link import render_link_fields
from a2kay.core.schema import require_type
from a2kay.core.schema.lists import ITEM_KIND
from a2kay.core.secret_names import refuse_secret_name
from a2kay.core.typed_errors import (
    EntityUnreadableError,
    IdExistsError,
    InvalidArgumentError,
    NotFoundError,
    VersionConflictError,
)
from a2kay.core.uri import ref as entity_ref
from a2kay.core.vault.attachments import WIRE_BYTES_LIMIT
from a2kay.core.writes.field_patch import apply_patch
from a2kay.core.writes.write_scope import WriteScope
from a2kay.services.content_checks import plain_quotes
from a2kay.services.entity.store import (
    AttachmentBytes,
    AttachmentRef,
    CreateOutcome,
    MoveOutcome,
    OverlayOutcome,
    SaveOutcome,
    duplicate_value,
    refuse_blocked,
    refuse_handle,
    refuse_server_owned,
)
from a2kay.services.excerpts import record_text_of
from a2kay.services.files.attachment_ops import AttachmentOps
from a2kay.services.files.id_minting import minted_id
from a2kay.services.files.placement import EntityPlacement
from a2kay.services.files.stored_names import StoredNames
from a2kay.services.files.write_steps import emit_companions, refuse_unplaceable_month, rewrite_declared_type
from a2kay.services.findings import Finding
from a2kay.services.indexes import IndexSet, SearchWriter
from a2kay.services.validation import ValidationResult, ValidationService
from a2kay.vaultfiles.attachments import AttachmentStore
from a2kay.vaultfiles.parse import parse, parse_as, unwritten
from a2kay.vaultfiles.render import render_aspects, render_identity, render_stamps
from a2kay.vaultfiles.walk import VaultReader, indexable_rels

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator, Callable, Mapping, Sequence
    from contextlib import AbstractAsyncContextManager
    from pathlib import Path

    from a2kay.core.schema import EntityType
    from a2kay.core.uri import EntityURI
    from a2kay.services.excerpts import RecordText
    from a2kay.services.graph.store import GraphStore
    from a2kay.services.ontology_store import OntologyStore


def _readable[Method: "Callable[..., object]"](method: Method) -> Method:
    """A verb's entity whose file does not parse fails ``entity_unreadable`` (error-catalogue D6).

    This store is the only code that parses entity files for a verb, so the parse error
    stops here: ``FrontmatterError`` stays inside ``core/files/frontmatter_io`` and never
    crosses the store boundary as an untyped ``ValueError``. The file is not touched.
    """

    @functools.wraps(method)
    def wrapped(self: object, ref: EntityURI, *args: object, **kwargs: object) -> object:
        try:
            return method(self, ref, *args, **kwargs)
        except frontmatter_io.FrontmatterError as exc:
            cause = str(exc).splitlines()[0] if str(exc) else type(exc).__name__
            msg = f"entity_unreadable: {ref.type}/{ref.id} does not parse ({cause})"
            raise EntityUnreadableError(msg, details={"ref": f"{ref.type}/{ref.id}", "cause": cause}) from exc

    return cast("Method", wrapped)


class VaultEntityStore:
    """:class:`EntityStore` over a real vault directory."""

    def __init__(
        self,
        *,
        vault_root: Path,
        ontology: OntologyStore,
        graph: GraphStore,
        validation: ValidationService | None = None,
        instance: str = "default",
        search: SearchWriter | None = None,
        write_scope: WriteScope | None = None,
    ) -> None:

        self._vault = vault_root
        self._ontology = ontology
        self._validation = validation or ValidationService(schemas=ontology, ref_resolver=graph)
        self._graph = graph
        self._instance = instance
        self._placement = EntityPlacement(vault_root, ontology, graph)
        self._attachments = AttachmentStore(vault_root)
        # The derived read models, refreshed as one. A write names the paths it touched;
        # which models exist is decided here, once.
        self._indexes = IndexSet.of(vault_root, ontology, graph, search)
        # The one write scope (server-owned-history D1): it serializes writes at the single
        # set of store handles (ADR-0029 / job-spoke) and commits what each write touched. This
        # store reports every path it writes, moves or removes to it. Standalone
        # construction gets its own, with no history.
        self._scope = write_scope or WriteScope()
        self._attachment_ops = AttachmentOps(
            placement=self._placement, attachments=self._attachments, scope=self._scope, indexes=self._indexes, read=self._read
        )

    # --- the critical section ---------------------------------------------

    def write(self) -> AbstractAsyncContextManager[None]:
        return self._write_scope()

    @contextlib.asynccontextmanager
    async def _write_scope(self) -> AsyncGenerator[None]:
        async with self._scope():
            yield

    # --- reads ------------------------------------------------------------

    def _schema(self, type_: str) -> EntityType:
        return require_type(self._ontology.schemas, type_)

    def _read(self, ref: EntityURI) -> tuple[Path, Document]:
        path = self._placement.existing_path(ref.type, ref.id)
        return path, frontmatter_io.read(path)

    def _entity(self, ref: EntityURI, path: Path, doc: Document) -> Entity:
        return parse_as(self._vault, self._placement.rel(path), doc, self._ontology.schemas, ref)

    @_readable
    def get(self, ref: EntityURI) -> Entity:
        path, doc = self._read(ref)
        return self._entity(ref, path, doc)

    def record_text(self, ref: EntityURI) -> RecordText | None:
        """What the record at ``ref`` offers to quote from (ADR 0065): its transcript, or a written projection."""
        path, doc = self._read(ref)
        entries = attachment_entries(doc.frontmatter.get("attachments"))
        return record_text_of(ref.type, entries, self._attachments.dir_for(path))

    def exists(self, ref: EntityURI) -> bool:

        try:
            self._placement.existing_path(ref.type, ref.id)
        except NotFoundError:
            return False
        return True

    def recover_entities(self, type_: str) -> list[Entity]:
        """Read this kind's files, including a write whose index refresh failed.

        Match paths before opening documents: unrelated entities cost no YAML reads.
        """
        placement = self._schema(type_).placement
        found: list[Entity] = []
        for rel in indexable_rels(self._vault):
            if placement.match(rel) is None:
                continue
            entity = self._entity_at(rel)
            if entity is None:
                msg = f"cannot recover {type_}: an unreadable entity needs the owner's repair"
                raise InvalidArgumentError(msg)
            if entity.type != type_:
                continue
            if self._graph.get_node(str(entity.ref)) is None:
                reader = self._applied(changed=[rel])
                path = self._vault / rel
                entity = self._entity(entity.ref, path, self._stored(reader, path))
            found.append(entity)
        return found

    # --- writes -----------------------------------------------------------

    def locate(self, ref: EntityURI) -> str:
        return self._placement.rel(self._placement.existing_path(ref.type, ref.id))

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
        refuse_handle(schema, fields)
        title = fields.get("title")
        title_text = str(title) if title not in (None, "") else None
        if id_ is not None and (problem := id_problem(schema, id_)) is not None:
            refuse_blocked(ValidationResult(severity="block", errors=(Finding("invalid_id", problem, field="id"),)))
        resolved_id = id_ if id_ is not None else minted_id(self._placement, schema, title_text, fields, parent)
        if id_ is not None and self._placement.retired(type_, resolved_id):
            msg = f"id_exists: {type_}/{resolved_id} belonged to a deleted entity, and an id is never given out twice; pick another id"
            raise IdExistsError(msg, details={"ref": f"{type_}/{resolved_id}"})
        args = self._placement.build_args(schema, id_=resolved_id, title=title_text, parent=parent, fields=fields)
        refuse_unplaceable_month(schema, args)
        path = self._placement.path_for(schema, args)
        # A note is a file like any other: one named like a secret file would never commit.
        refuse_secret_name(self._placement.rel(path), argument="id")
        ref = entity_ref(type_, resolved_id)
        # An id collision is by (type, id) — independent of the name, which may differ.
        # All three matter: the path and the same-id file catch what the index has never
        # seen, the node catches an entity whose file the pattern would place elsewhere.
        if path.exists() or self._placement.id_on_disk(schema, args) or self._graph.get_node(str(ref)) is not None:
            msg = f"id_exists: {type_}/{resolved_id}"
            raise IdExistsError(msg, details={"ref": f"{type_}/{resolved_id}"})

        now = datetime.now(UTC)
        # What the caller wrote, then what the server writes — nothing else
        # (kinds-without-templates).
        doc = Document(frontmatter=render_link_fields(dict(fields)), body=body or "")
        if schema.handle is not None and parent is not None:
            doc.frontmatter["handle"] = self._placement.mint_handle(parent)
        render_identity(doc.frontmatter, schema=schema, type_=type_, id_=resolved_id)
        render_aspects(doc.frontmatter, schema=schema, installed=self._ontology.installed_plugins())
        render_stamps(doc.frontmatter, created=now, updated=now)
        warnings = self._validate_or_raise(type_, doc, parent=parent)
        duplicate_value(schema, doc.frontmatter, self._holders(type_), ref)
        if dry_run:
            would = unwritten(type_, doc, self._ontology.schemas).model_copy(update={"id": resolved_id})
            return CreateOutcome(entity=would, companions=[], warnings=warnings)
        frontmatter_io.write(path, doc)
        emitted = emit_companions(self._placement, self._ontology, self._vault, schema, parent_dir=path.parent, now=now)
        WriteScope.touched(self._placement.rel(path), *emitted, entity=str(ref))
        # Every file this wrote, not just the one it was asked for: `apply` takes a
        # COMPLETE statement of what moved, and a companion left out of it is a file on
        # disk that no index knows about.
        reader = self._applied(changed=[self._placement.rel(path), *emitted])
        companions = [e for rel in emitted if (e := self._entity_at(rel)) is not None]
        return CreateOutcome(entity=self._entity(ref, path, self._stored(reader, path)), companions=companions, warnings=warnings)

    @_readable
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
        schema = self._schema(ref.type)
        refuse_handle(schema, [*fields, *add, *remove])
        specs = schema.fields
        kinds = self._ontology.schemas.keys()

        def patch(fm: dict[str, object]) -> None:
            apply_patch(fm, specs, kinds, fields=fields, add=add, remove=remove)
            render_aspects(fm, schema=schema, installed=self._ontology.installed_plugins())

        def anchor(fm: dict[str, object]) -> None:
            fm.update(anchored)

        return self._rewrite(
            ref, patch, body=body, if_version=if_version, force=force, on_change=anchor if anchored else None, dry_run=dry_run
        )

    def record_attachments(self, ref: EntityURI, entries: Sequence[AttachmentEntry]) -> SaveOutcome:
        recorded = [e.model_dump() for e in entries]
        return self._rewrite(ref, lambda fm: fm.__setitem__("attachments", recorded))

    @_readable
    def _rewrite(
        self,
        ref: EntityURI,
        patch: Callable[[dict[str, object]], None],
        *,
        body: str | None = None,
        if_version: str | None = None,
        force: bool = False,
        on_change: Callable[[dict[str, object]], None] | None = None,
        dry_run: bool = False,
    ) -> SaveOutcome:
        """Read-patch-write one entity's file: comments, key order and keys the patch does
        not name survive (D5). Stamps ``updated`` only when the patch changes something.

        ``on_change`` is a second patch applied only to a write that changes something —
        the anchoring of links already in the file (links-as-values D7a), which must never
        turn a no-op into a write."""
        path = self._placement.existing_path(ref.type, ref.id)

        def patched(current: Document, *, changing: bool = False) -> Document:
            fm = dict(current.frontmatter)
            patch(fm)
            if changing and on_change is not None:
                on_change(fm)
            return current.with_frontmatter(render_link_fields(fm), body=body)

        # The no-op probe, and it has to read the version BEFORE patching: `merge_into`
        # (what `with_frontmatter` calls) merges into the base map IN PLACE, so patching
        # the document we are comparing against would leave it equal to itself and every
        # write would report that it changed nothing. A stale `parent:` key is not a
        # change by itself; it leaves on the next real write.
        current = frontmatter_io.read(path)
        sits_under = self._entity(ref, path, current).parent
        before = version.compute_version(current)
        if version.compute_version(patched(current)) == before:
            return SaveOutcome(entity=self._entity(ref, path, frontmatter_io.read(path)), changed=False)

        warnings: list[str] = []

        def merge(doc: Document) -> Document:
            before = unwritten(ref.type, doc, self._ontology.schemas)
            # `patched` merges into the document's lists in place: the entity as stored must not move with it. The stored
            # one has an address, so a rule can read its record (a call's transcript, a2kay-ba8o.35).
            before = before.model_copy(update={"id": ref.id, "fields": copy.deepcopy(dict(before.fields))})
            out = patched(doc, changing=True)
            # System-managed timestamp (entity-crud): bump `updated`, keep `created`.
            render_stamps(out.frontmatter, created=None, updated=datetime.now(UTC))
            warnings[:] = self._validate_or_raise(ref.type, out, parent=sits_under, held=before)
            duplicate_value(self._schema(ref.type), out.frontmatter, self._holders(ref.type), ref)
            return out

        if dry_run:
            # Every check the write makes, none of its effects: the precondition, then the merged document validated.
            # A fresh read, as the write merges into: the probe above patched `current` in place, so merging into it
            # would hold the stored copy equal to the patched one and hide every rule on what the write adds (a2kay-ba8o.72).
            self._check_precondition(ref, path, if_version, force=force)
            merge(frontmatter_io.read(path))
            return SaveOutcome(entity=self._entity(ref, path, current), changed=True, warnings=warnings)
        try:
            version.write_with_precondition(path, merge=merge, if_version=if_version, force=force)
        except VersionConflictError as exc:
            exc.current = self._entity(ref, path, frontmatter_io.read(path))
            raise
        WriteScope.touched(self._placement.rel(path), entity=str(ref))
        reader = self._applied(changed=[self._placement.rel(path)])
        return SaveOutcome(entity=self._entity(ref, path, self._stored(reader, path)), changed=True, warnings=warnings)

    @_readable
    def stamp_external_edit(self, ref: EntityURI, at: datetime) -> None:
        """Record that someone changed this entity's file outside a2kay, at ``at``.

        ``updated`` moves to ``at`` — the time the edit was observed, not the file's
        mtime, which a checkout resets — and a file with no ``created`` gets one
        (entity-is-fields-and-meta D3). Nothing else in the file changes and nothing is
        validated: the edit is the owner's. The indexes are refreshed here, so the
        watcher's echo of this write finds no divergence and stamps nothing.

        Touches no path on the write scope: the caller's external-edit batch commits the
        file with the edit it records. On this store only — a memory store has no
        out-of-band writers.
        """
        path = self._placement.existing_path(ref.type, ref.id)
        doc = frontmatter_io.read(path)
        fm = dict(doc.frontmatter)
        render_stamps(fm, created=at if "created" not in fm else None, updated=at)
        frontmatter_io.write(path, doc.with_frontmatter(fm))
        self._indexes.apply(changed=[self._placement.rel(path)])

    @_readable
    def move(self, ref: EntityURI, *, parent: EntityURI | None, if_version: str | None = None, force: bool = False) -> MoveOutcome:
        schema = self._schema(ref.type)
        old_path = self._placement.existing_path(ref.type, ref.id)
        self._check_precondition(ref, old_path, if_version, force=force)
        old_rel = self._placement.rel(old_path)
        old_inbox_items = schema.placement.match(old_rel) or {}
        new_args: dict[str, object] = {**old_inbox_items, "id": ref.id}  # id preserved; only the location may change
        new_handle: int | None = None
        if parent is not None:
            new_args["parent_path"] = self._placement.parent_path_of(parent)
            # Another parent is another place to be numbered in: the id stays, the handle is minted anew.
            if schema.handle is not None and new_args["parent_path"] != old_inbox_items.get("parent_path"):
                new_handle = self._placement.mint_handle(parent)
        new_path = self._placement.path_for(schema, new_args)

        is_container = schema.placement.is_container
        old_descendants = [self._placement.rel(p) for p in sorted(old_path.parent.rglob("*.md"))] if is_container else []
        self._placement.relocate(schema, old_path, new_path)
        if not is_container:
            # A leaf's attachments sit in a sibling folder named after it; they travel too,
            # or the manifest would name files left behind at the old place.
            self._move_leaf_attachments(old_path, new_path, entity=str(ref))
        rewrite_declared_type(self._placement, self._ontology, new_path)
        if new_path != old_path:
            # A move is a change: stamping `updated` changes the version, so a writer holding the
            # one from before the move is refused instead of passing its check (mcp-feedback r3 W4).
            moved_doc = frontmatter_io.read(new_path)
            stamped = dict(moved_doc.frontmatter)
            if new_handle is not None:
                stamped["handle"] = new_handle
            render_stamps(stamped, created=None, updated=moved_stamp(parse_timestamp(stamped.get("updated"))))
            frontmatter_io.write(new_path, moved_doc.with_frontmatter(stamped))
        new_rel = self._placement.rel(new_path)
        if is_container:
            # The whole folder travelled: stage both folders so every child and every
            # attachment is recorded as moved, and name the entity file's relocation.
            WriteScope.touched(self._placement.rel(old_path.parent), self._placement.rel(new_path.parent), entity=str(ref))
        WriteScope.moved(old_rel, new_rel, entity=str(ref))
        # A container carries its whole directory, so every descendant's path changed
        # too — naming only the container's own file would leave every child indexed at
        # a path that no longer exists.
        moved = [self._placement.rel(p) for p in sorted(new_path.parent.rglob("*.md"))] if is_container else []
        removed = [old_rel, *old_descendants]
        reader = self._applied(removed=removed, changed=[self._placement.rel(new_path), *moved])
        return MoveOutcome(entity=self._entity(ref, new_path, self._stored(reader, new_path)))

    def _check_precondition(self, ref: EntityURI, path: Path, if_version: str | None, *, force: bool) -> None:
        """The delete/move precondition; a stale one carries the entity as it is now."""
        try:
            version.check_precondition(path, if_version, force=force)
        except VersionConflictError as exc:
            exc.current = self._entity(ref, path, frontmatter_io.read(path))
            raise

    def _move_leaf_attachments(self, old_path: Path, new_path: Path, *, entity: str) -> None:
        old_dir, new_dir = self._attachments.dir_for(old_path), self._attachments.dir_for(new_path)
        if old_dir == new_dir or not old_dir.is_dir():
            return
        new_dir.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(old_dir, new_dir)
        WriteScope.touched(self._placement.rel(old_dir), self._placement.rel(new_dir), entity=entity)

    @_readable
    def remove(self, ref: EntityURI, *, if_version: str | None = None, force: bool = False) -> None:
        """Delete an entity: its note and attachments directory leave the disk, and the
        removal is a commit, so history and the remote keep them (server-owned-history D10).
        """
        path = self._placement.existing_path(ref.type, ref.id)
        self._check_precondition(ref, path, if_version, force=force)
        rel = self._placement.rel(path)
        attachments = self._attachments.dir_for(path)
        if attachments.is_dir():
            WriteScope.touched(self._placement.rel(attachments), entity=str(ref))
            shutil.rmtree(attachments)
        path.unlink()
        with contextlib.suppress(OSError):  # a container's folder, now empty; git keeps no folders
            path.parent.rmdir()
        WriteScope.touched(rel, entity=str(ref))
        if retired := self._placement.retire(ref.type, ref.id, numeric=self._schema(ref.type).id.type == "number"):
            WriteScope.touched(retired, entity=str(ref))
        self._indexes.apply(removed=[rel])

    def write_overlay(self, ref: EntityURI, *, suffix: str, fields: Mapping[str, object] = {}, body: str = "") -> OverlayOutcome:
        """Write a derived sibling of an entity — the ``*.distilled.md`` overlay.

        Anchored on an existing entity (missing → ``not_found``) and written at its stem
        plus ``suffix``, so it can only append and never clobber the kernel. Deliberately
        refreshes no index: overlays are indexer-skipped, and a derived write must never
        reach the trigger bus or a regen job could re-fire on its own output.
        """
        anchor = self._placement.existing_path(ref.type, ref.id)
        overlay = anchor.with_name(anchor.stem + suffix)
        doc = Document(frontmatter=dict(fields), body=plain_quotes(body))
        frontmatter_io.write(overlay, doc)
        WriteScope.touched(self._placement.rel(overlay), entity=str(ref))
        return OverlayOutcome(version=version.compute_version(doc), location=self._placement.rel(overlay))

    # --- attachments ------------------------------------------------------

    @_readable
    def attach(
        self,
        ref: EntityURI,
        *,
        file_path: str | None = None,
        data: bytes | None = None,
        name: str | None = None,
        media_type: str | None = None,
        role: str = "supporting",
    ) -> AttachmentEntry:
        return self._attachment_ops.attach(ref, file_path=file_path, data=data, name=name, media_type=media_type, role=role)

    @_readable
    def record_projection(
        self, ref: EntityURI, name: str, *, sha256: str | None, projection: AttachmentProjection, text: str | None
    ) -> bool:
        """Write attachment ``name``'s projection file and record ``projection`` on its entry (ADR 0054).

        Server-written and event-free: the job that converted the file calls it, and nothing
        else may write a projection. ``sha256`` is the hash of the bytes the job converted; an
        entry that now holds other bytes, or is gone, is left for the next run and False is
        returned. ``text`` is the projection's Markdown, ``None`` when there is none to write.
        """
        return self._attachment_ops.record_projection(ref, name, sha256=sha256, projection=projection, text=text)

    @_readable
    def read_projection(self, ref: EntityURI, name: str) -> str:
        """The text of attachment ``name``'s projection file; ``not_found`` when it is not on disk."""
        return self._attachment_ops.read_projection(ref, name)

    @_readable
    def describe_attachment(self, ref: EntityURI, name: str | None) -> AttachmentRef:
        return self._attachment_ops.describe_attachment(ref, name)

    @_readable
    def read_attachment(self, ref: EntityURI, name: str | None, *, limit: int = WIRE_BYTES_LIMIT) -> AttachmentBytes:
        return self._attachment_ops.read_attachment(ref, name, limit=limit)

    # --- internals --------------------------------------------------------

    def _holders(self, type_: str) -> Callable[[str, str], list[str]]:
        """Who of ``type_`` holds a value in a field, by the graph's property index."""

        def held(name: str, value: str) -> list[str]:
            return [n.uri for n in self._graph.query_nodes(type_=type_, where={name: value}, limit=5)]

        return held

    def _validate_or_raise(self, type_: str, doc: Document, *, parent: EntityURI | None = None, held: Entity | None = None) -> list[str]:
        """Refuse a document its kind or a content rule blocks; a list item is also held to the item fields
        of the list it sits in. The label rule reads the linked entities' names from this store."""
        above = self._entity_above(parent) if type_ == ITEM_KIND else None
        entity = unwritten(type_, doc, self._ontology.schemas, parent)
        return refuse_blocked(
            self._validation.validate_entity(
                entity, parent=above, names=StoredNames(self, self._graph, self._vault), held=held, writing=True
            )
        )

    def _entity_above(self, parent: EntityURI | None) -> Entity | None:
        return self.get(parent) if parent is not None and self.exists(parent) else None

    def _applied(self, *, changed: Sequence[str] = (), removed: Sequence[str] = ()) -> VaultReader:
        """Refresh the derived models after a write, and hand back the reader they read the files through.

        The reader holds every changed file as the models parsed it, after the write: the write's own answer
        is made from it, not from one more read of the same file.
        """
        reader = VaultReader(self._vault)
        self._indexes.apply(changed=changed, removed=removed, reader=reader)
        return reader

    def _stored(self, reader: VaultReader, path: Path) -> Document:
        """The file at ``path`` as ``reader`` read it after the write (read afresh only when it could not be)."""
        doc = reader.document(self._placement.rel(path))
        return frontmatter_io.read(path) if doc is None else doc

    def _entity_at(self, rel: str) -> Entity | None:
        return parse(self._vault, rel, frontmatter_io.read(self._vault / rel), self._ontology.schemas)


__all__ = ["VaultEntityStore"]
