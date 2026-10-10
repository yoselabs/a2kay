"""EntityRouter — the entity verbs over :class:`~a2kay.services.entity_store.EntityStore`.

Generic CRUD over any registered type, addressed by ``ref`` (``type/id``, or a name one
entity answers to — mcp-wire-v2 D4). The router knows the wire: which arguments an agent
may send, what shape comes back, what is audited, and what is announced on the change
bus. It does not know where anything is stored.

Every ``Path`` operation — pattern resolution, atomic writes, the version precondition,
id minting, attachment bytes, relocation, index refresh — belongs to the store. What
stays here is the part that is genuinely about the verb:

1. normalizing what arrived off the wire (one notion of absence, once), and resolving the
   addressing arguments through :mod:`a2kay.services.addressing`,
2. the graph POLICY checks — may this type sit under that parent, would deleting this
   orphan a structural child — which are about what an entity may *be*,
3. the create fingerprint that turns a retried create into the first one (D15),
4. ``@audited`` (ADR 0011) and the post-commit ``ChangeEvent``.

A write takes the store's critical section for its whole body (``async with
store.write():``), not per call: a create composes, writes, attaches, emits companions
and re-indexes, and per-call locking would let another writer land between any two.
"""

from __future__ import annotations

import contextlib
import hashlib
from collections.abc import Collection, Mapping, Sequence
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Annotated, Any, Literal, cast

from any_markdown import Markdown, WikiLink, parse_one
from lean_wire import is_empty
from pydantic import Field

from a2kay.core.attachments import WIRE_BYTES_LIMIT, is_text_media, text_window
from a2kay.core.body_edits import Edit, apply_edits
from a2kay.core.call_context import CLI_PRINCIPAL, base_visibility, current_call
from a2kay.core.coerce import str_seq
from a2kay.core.entity import SERVER_OWNED, Projection, format_timestamp, projection_of
from a2kay.core.events import ChangeEventBus, publish_change
from a2kay.core.field_patch import member_label, same_member
from a2kay.core.fingerprint import create_fingerprint
from a2kay.core.link import Link
from a2kay.core.schema import effective_fields
from a2kay.core.sensitivity import parse_level, rank, require_visible
from a2kay.core.typed_errors import (
    IdExistsError,
    InvalidArgumentError,
    LinkTargetKindError,
    ReferencedRequiredError,
    SecretFileNameError,
    SensitivityLowerError,
    ServerOwnedKeyError,
    UnknownTypeError,
    ValidationFailedError,
    VersionConflictError,
)
from a2kay.core.uri import canonical_id, resolution_key
from a2kay.core.uri import parse as parse_uri
from a2kay.core.uri import ref as entity_ref
from a2kay.core.version import partial, split_partial, unseal
from a2kay.routers import _base as verb
from a2kay.routers._entity_helpers import EntityHelpers, reject_double_escaped
from a2kay.services import addressing
from a2kay.services.audit_middleware import audited
from a2kay.services.consent import note_exposed, visibility_for
from a2kay.services.discovery import kind_structure
from a2kay.services.entity_store import refuse_blocked
from a2kay.services.entity_view import entity_level, entity_view
from a2kay.services.files import attachments as attach_rules
from a2kay.services.files.attachments import _MAX_ATTACHMENT_BYTES
from a2kay.services.files.store import VaultEntityStore
from a2kay.services.link_resolution import LinkResolver, Resolution, unresolved_mentions
from a2kay.services.validation import Finding, ValidationResult, ValidationService
from a2kay.wire.models import (
    Attach,
    AttachmentResult,
    BodyEdit,
    CreateResult,
    DeleteResult,
    EntityRead,
    Sensitive,
    WriteResult,
)

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator, Generator
    from pathlib import Path

    from a2kay.core.entity import Entity
    from a2kay.core.schema import FieldSpec
    from a2kay.core.sensitivity import Visibility
    from a2kay.core.uri import EntityURI
    from a2kay.core.write_scope import WriteScope
    from a2kay.services.entity_store import EntityStore
    from a2kay.services.graph_store import GraphReads, GraphStore
    from a2kay.services.indexes import SearchWriter
    from a2kay.services.ontology_store import OntologyStore


# CLI + internal-spoke surface: off the agent MCP surface, but on the HTTP ``api``
# surface so in-process loopback jobs (ADR-0029) can invoke it over the internal spoke.
_SPOKE: tuple[verb.Surface, ...] = ("cli", "api")

#: How long a create stays the one a retry returns (mcp-wire-v2 D15).
DEDUPE_WINDOW = timedelta(minutes=15)

#: The checks that refuse a write for its fields; their refusal carries the kind.
_FIELD_CHECKS = frozenset(
    {
        "undeclared_field",
        "required_field",
        "type_coerce",
        "wrong_type",
        "invalid_value",
        "invalid_status",
        "link_format",
        "link_target",
        "link_not_found",
    }
)

#: What a field the file does not hold compares as: never equal to a value sent.
_ABSENT = object()

#: The wire's `attach` member names, by the argument name the store reports.
_ATTACH_ARGUMENTS = {"file_path": "attach.local_file", "name": "attach.name", "media_type": "attach.media_type"}


class EntityRouter(EntityHelpers, verb.Router):
    slug = "entity"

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
        events: ChangeEventBus | None = None,
        store: EntityStore | None = None,
    ) -> None:
        super().__init__()
        # The one validation every router wires (ADR 0006/0008); a test or a standalone
        # router that has no other gets the vault's own, as AdminRouter does.
        validation = validation or ValidationService(schemas=ontology, ref_resolver=graph)
        self._vault = vault_root
        self._ontology = ontology
        self._graph: GraphReads = graph  # reads only (architecture review 4)
        self._instance = instance
        # Documents and every write. `store` is injectable so a test can drive the verbs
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
        # Post-commit change bus (change-events). No bus (CLI / unit tests) → publishing
        # is a no-op.
        self._events = events
        # Link field values the caller names are resolved here, before the store
        # validates and writes (links-as-values D3), so both storages receive `Link`s.
        self._links = LinkResolver(graph, ontology)
        # What a write sends is checked against its fields before the store sees it.
        self._validation = validation

    # --- reads ------------------------------------------------------------

    @verb.read()
    @audited("entity.read")
    async def read(self, *, ref: str, section: str | None = None, sensitive: Sensitive | None = None) -> EntityRead:
        """Read one entity by `ref` (`type/id` or a name): title, ancestors, fields (links as {ref, title}, defaults
        filled in), body, meta (its version is what `update` takes), and up to 20 links in and out with titles and
        edge names; more with `find(backlinks_of=…, edge=…)`. A read stays under 12 KB: past that, the body is its
        opening paragraphs and an outline lists the sections (id, heading, chars). `section=<id>` returns that part
        alone, with ref, title and version but no fields or links; "*" returns everything. A read that shows less
        than the whole body returns a version ending `~part`: good for any update except a whole `body`. Private and restricted
        content is withheld; `sensitive` opts in.
        """
        visibility = await visibility_for(sensitive)
        address = self._address(ref, visibility)
        entity = self._store.get(address)
        schema = self._ontology.schemas.get(entity.type)
        view = entity_view(entity, schema, self._graph, section=section, visibility=visibility)
        # The entity's own level, and the level of each sensitive field the read showed.
        shown = [f.sensitivity for f in (schema.fields if schema is not None else ()) if f.sensitivity and f.name in view.fields]
        note_exposed([(view.ref, view.sensitivity), *((view.ref, level) for level in shown)])
        return view

    # --- writes -----------------------------------------------------------

    @verb.write(hints=verb.ADDS)
    @audited("entity.create")
    async def create(
        self,
        *,
        type_: Annotated[str, Field(alias="type")],
        title: str,
        id_: Annotated[str | None, Field(alias="id")] = None,
        parent: str | None = None,
        fields: dict[str, Any] | None = None,
        body: str | None = None,
        attach: Attach | None = None,
    ) -> CreateResult:
        """Create an entity of `type` titled `title`. Omit `id` to have one minted. `parent` and link fields take
        `type/id` or a name. Safe to retry after a timeout: an identical create within 15 minutes returns the first
        entity.
        """
        reject_double_escaped(body)
        attach = _attach_of(attach)
        visibility = base_visibility(current_call())
        # Normalized once, here at the verb: everything below takes plain values.
        supplied_id = None if is_empty(id_) else canonical_id(id_)
        given = _fields_in(fields or {}, argument="fields")
        if "title" in given:
            msg = "invalid_argument: title is its own argument, not a field"
            raise InvalidArgumentError(msg, details={"argument": "fields", "value": ["title"]})
        _refuse_line_break(title)
        if any(f.name == "arrived_at" for f in self._schema(type_).fields) and "arrived_at" not in given:
            # A capture arrives when it is created: without it new captures sorted by
            # `created` and migrated ones by `arrived_at` (mcp-feedback r3 W9).
            given["arrived_at"] = format_timestamp(datetime.now(UTC))
        parent_ref = self._parent(parent, visibility)
        # Read and checked before anything is written: a refused attach used to leave the
        # entity behind, and every retry another (attach-allowlist r6).
        staged = self._stage(attach, type_) if attach is not None else None
        attach_sha = hashlib.sha256(staged[0]).hexdigest() if staged is not None else None
        async with self._store.write(), self._refusal_carries_kind(type_):
            self._check_composition_or_raise(child_type=type_, parent_ref=_ref_text(parent_ref))
            sent = {"title": title, **given}
            resolution = self._links.resolve_input(type_, sent, visibility=visibility)
            own = _own_keys(type_, supplied_id, sent)
            self._refuse_input(type_, sent, resolution, self._links.mention_findings(body or "", held="", own=own, visibility=visibility))
            resolved = resolution.fields
            fingerprint = create_fingerprint(type_, _ref_text(parent_ref), resolved, body, [attach_sha] if attach_sha else [])
            first = self._first_create(type_, fingerprint, supplied_id)
            if first is not None:
                return first
            outcome = self._store.create(type_, id_=supplied_id, parent=parent_ref, fields=resolved, body=body)
            entity = outcome.entity
            if self._attach_staged(entity.ref, attach, staged):
                # Re-read: the attachment changed the entity, so the version the caller
                # is handed must be the one stored now, not before.
                entity = self._store.get(entity.ref)
            emitted = [f"{c.type}/{c.id}" for c in outcome.companions]
            mentions = unresolved_mentions(self._graph, str(entity.ref), visibility=visibility)
        publish_change(self._events, entity.ref, "created", instance=self._instance)
        return CreateResult(
            ref=f"{entity.type}/{entity.id}",
            version=_version(entity),
            changed=True,
            emitted=emitted,
            warnings=[*resolution.waits, *self._same_title(entity, title, visibility)],
            unresolved_mentions=mentions,
        )

    def _same_title(self, entity: Entity, title: str, visibility: Visibility) -> list[str]:
        """A warning naming the other entities of this kind with this title: a second capture
        with the same title was created silently, and the inbox holds such pairs (r3 W7)."""
        mine = f"{entity.type}/{entity.id}"
        twins = [
            f"{n.type}/{n.id}"
            for n in self._graph.nodes_named(title, visibility=visibility)
            if n.type == entity.type and f"{n.type}/{n.id}" != mine and (n.title or "").casefold() == title.casefold()
        ]
        if not twins:
            return []
        return [f"same_title: {', '.join(twins[:5])} already has this title; if it is the same thing, update it and delete {mine}"]

    def _attach_staged(self, ref: EntityURI, attach: Attach | None, staged: tuple[bytes, str] | None) -> bool:
        """Store what :meth:`_stage` read; ``False`` when there is nothing to attach."""
        if attach is None or staged is None:
            return False
        with _attach_arguments():
            self._store.attach(ref, data=staged[0], name=staged[1], media_type=attach.media_type, role=attach.role)
        return True

    def _stage(self, attach: Attach, onto: Entity | str) -> tuple[bytes, str]:
        """The bytes and name ``attach`` would store on ``onto`` (an entity, or the type of one
        about to be created), read and checked against every rule; writes nothing."""
        if isinstance(onto, str):
            existing: list[dict[str, Any]] = []
            ref = onto
        else:
            existing = [a.model_dump() for a in onto.meta.attachments] if onto.meta is not None else []
            ref = f"{onto.type}/{onto.id}"
        with _attach_arguments():
            data, default = attach_rules.read_local_file(attach.local_file, self._vault)
            name = attach.name or default
            attach_rules.prepare(existing, ref=ref, data=data, name=name, media_type=attach.media_type, role=attach.role)
        return data, name

    @verb.write(hints=verb.CHANGES)
    @audited("entity.update")
    async def update(
        self,
        *,
        ref: str,
        version: str,
        title: str | None = None,
        parent: str | None = None,
        fields: dict[str, Any] | None = None,
        add: dict[str, Any] | None = None,
        remove: dict[str, Any] | None = None,
        body: str | None = None,
        edits: list[BodyEdit] | None = None,
        force: bool = False,
        attach: Attach | None = None,
        projection: dict[str, Any] | None = None,
    ) -> WriteResult:
        """Change an entity; fields not named are kept. `fields` sets each value it names, replacing it whole (a list
        too); null removes the field; an object (`extra` too) merges by key, null removing a key. A `set[…]` field
        (see `intro(kind=…)`) is never sent in `fields`: `add` and `remove` change its members, shaped like
        `fields` (`add={"evidence": ["signal/12"]}`, nested for a set inside an object); remove applies first, and
        the result's members field lists each set after the write. `parent` moves it (its ref and links stay). To change
        the body, prefer `edits`: each replaces `old_string` with `new_string`, copied exactly from a read; it must
        occur once, or set `replace_all`; all apply or none. `body` replaces the whole body and needs a read of the
        whole body: a version ending `~part` (a cut read or one section) is refused with `body`. `version` comes from
        `read`; a stale one is refused with the current entity; `force` skips that check.
        """
        changes, part = _body_change(body, edits, version)
        attach = _attach_of(attach)
        call = current_call()
        visibility = base_visibility(call)
        address = self._address(ref, visibility)
        schema = self._schema(address.type)
        given, adding, removing = _patch_in(schema.fields, fields, add, remove)
        if title is not None:
            _refuse_line_break(title)
            given["title"] = title
        sent = self._without_unchanged_defaults(address, given)
        new_parent = self._parent(parent, visibility) if parent is not None else None
        async with self._store.write(), self._refusal_carries_kind(address.type):
            current = self._store.get(address)
            version = unseal(version, _version(current))
            staged = self._stage(attach, current) if attach is not None else None
            # A set sent back as it is held is no change; any other set in `fields` is refused.
            sent = _refuse_sets_in_fields(schema.fields, current.fields, sent, self._ontology.schemas.keys())
            if call is not None and call.principal != CLI_PRINCIPAL:
                self._refuse_lowering(current, sent, new_parent)
            sent = self._keep_old_title(address, current, sent)
            resolution = self._links.resolve_input(address.type, sent, visibility=visibility, held=current.fields)
            # A value sent back as the file already holds it is no new value: a read sent
            # back whole writes, whatever an older file held. A null only removes.
            changed_in = {k: v for k, v in sent.items() if current.fields.get(k, _ABSENT) != v}
            self._refuse_input(address.type, _without_nulls(changed_in), resolution)
            fields_in = resolution.fields
            added = self._links.resolve_input(address.type, adding, visibility=visibility, held=current.fields)
            self._refuse_input(address.type, adding, added)
            # Links already in the file are anchored when they bind uniquely — on a write
            # that changes something, never as a write of their own (D7a).
            anchored = self._links.anchor_stored(address.type, current.fields, sent={*fields_in, *adding, *removing})
            # `version` is checked first, even when nothing but the parent changes, so a stale
            # parent-only update is `version_conflict` before anything else is asked.
            with self._conflict_carries_current():
                _require_version(current, version, force=force)
            if changes is not None:
                body = apply_edits(current.body, changes)
            if body is not None:
                self._refuse_new_broken_links(address, current, sent, body, visibility)
            with self._conflict_carries_current():
                outcome = self._store.save(
                    address,
                    fields=fields_in,
                    add=added.fields,
                    remove=removing,
                    body=body,
                    if_version=version,
                    force=force,
                    anchored=anchored,
                )
            changed = outcome.changed
            if new_parent is not None and current.parent != new_parent:
                self._check_composition_or_raise(child_type=address.type, parent_ref=_ref_text(new_parent))
                self._store.move(address, parent=new_parent, if_version=None, force=force)
                changed = True
            if projection is not None:
                projected = self._store.set_projection(address, _projection(projection))
                changed = changed or projected.changed
            changed = self._attach_staged(address, attach, staged) or changed
            entity = self._store.get(address)
            mentions = unresolved_mentions(self._graph, str(address), visibility=visibility)
        # An unchanged write is not a change: no event, so a trigger cannot re-fire on
        # an agent's identical resend of its own output.
        if changed:
            publish_change(self._events, address, "updated", instance=self._instance)
        return WriteResult(
            ref=f"{address.type}/{address.id}",
            # A write after a partial read that did not send a whole body has still not shown it.
            version=partial(_version(entity)) if part else _version(entity),
            changed=changed,
            warnings=[*resolution.waits, *added.waits],
            unresolved_mentions=mentions,
            members=_members(schema.fields, entity.fields, {**removing, **adding}, self._ontology.schemas.keys()),
        )

    @verb.write(surfaces=_SPOKE)
    @audited("entity.write_distilled")
    async def write_distilled(self, *, ref: str, body: str, fields: dict[str, Any] | None = None) -> WriteResult:
        """Write an entity's ``*.distilled.md`` overlay sibling (distilled-overlay).

        The overlay is a regen target (ADR 0016), not an entity: it is anchored on an
        existing entity (missing → ``not_found``) and written at the entity file's stem
        plus ``.distilled.md``, so it can only ever append the suffix and never clobber the
        kernel. Overlays are indexer-skipped, so the store refreshes no derived model for
        them and this publishes no ChangeEvent (a distilled write must never reach the
        trigger bus, or a regen job could re-fire on its own output). Still ``@audited``
        and inside the store's write scope (single-writer).
        """
        from a2kay.core import vault_paths  # noqa: PLC0415 — the overlay suffix only this spoke verb names

        reject_double_escaped(body)
        address = self._address(ref, base_visibility(current_call()))
        async with self._store.write():
            overlay = self._store.write_overlay(address, suffix=vault_paths.DERIVED_SUFFIX, fields=fields or {}, body=body)
        return WriteResult(ref=f"{address.type}/{address.id}", version=overlay.version, changed=True)

    @verb.write(hints=verb.CHANGES)
    @audited("entity.delete")
    async def delete(self, *, ref: str, version: str | None = None, force: bool = False) -> DeleteResult:
        """Delete an entity. Refused while it holds children (move or delete them first), and while a `[[link]]`
        names it (`details.links`) unless `force`: then a link in a body becomes its plain text, a link in a field is
        removed, and the result names the entities touched. History keeps it.
        """
        address = self._address(ref, base_visibility(current_call()))
        uri = str(address)
        async with self._store.write():
            if version is not None:
                version = unseal(version, _version(self._store.get(address)))
            # Children are never orphaned, not even by `force`: a forced delete of a parent left
            # them at the top level, where nobody looks (mcp-feedback r3 W3).
            children = [addressing.ref_of(n.uri) for n in self._graph.contains(uri, transitive=False) if n.derived_from is None]
            if children:
                msg = f"has_children: {address.type}/{address.id} holds {len(children)} children; move or delete them first"
                raise ReferencedRequiredError(
                    msg,
                    hint="move each child with update(parent=…) or delete it, then delete this",
                    details={"ref": f"{address.type}/{address.id}", "children": children[:50], "reason": "has_children"},
                )
            required: list[str] = []
            # A `[[…]]` naming it would be a broken ref once it is gone (zero broken refs).
            named = [e for e in self._graph.backlinks(uri) if e.origin in {"wikilink", "frontmatter_ref"}]
            # Where each link sits decides how to remove it: a body link by `edits`, a field by
            # `remove`, or `fields` with null (r9: both read as the same ref and text, and the hint named only edits).
            links = [{"ref": addressing.ref_of(e.source_uri), "text": e.text, "via": _via(e.edge_type)} for e in named]
            by_source: dict[str, set[str]] = {}
            for e in named:
                by_source.setdefault(e.source_uri, set()).add(e.key)
            if force:
                self._refuse_emptied_required(by_source)
            if links and not force:
                msg = f"referenced_required: {address.type}/{address.id}"
                raise ReferencedRequiredError(
                    msg,
                    hint=(
                        "remove each link in details.links: via body with update(edits=…), via field:<name> with "
                        "update(remove={<name>: [<ref>]}) for a set, update(fields={<name>: null}) otherwise; "
                        "or pass force=true, which does both"
                    ),
                    details={"ref": f"{address.type}/{address.id}", "links": links},
                )
            with self._conflict_carries_current():
                self._store.remove(address, if_version=version, force=force)
            # A forced delete leaves no broken ref: a body link becomes its text, a field link goes.
            unlinked = [source for source, keys in by_source.items() if self._unlink(source, keys)]
            required = list(dict.fromkeys([*required, *map(addressing.ref_of, unlinked)]))
        publish_change(self._events, address, "deleted", instance=self._instance)
        for source in unlinked:
            publish_change(self._events, parse_uri(source), "updated", instance=self._instance)
        return DeleteResult(ref=f"{address.type}/{address.id}", dangling_referrers=required)

    # --- attachments (entity-attachments) ---------------------------------

    @verb.read()
    @audited("entity.attachment")
    async def attachment(
        self,
        *,
        ref: str,
        name: str | None = None,
        format_: Annotated[str, Field(alias="format")] = "bytes",
        lines: str | None = None,
        bound: Literal["wire", "store"] = "wire",
    ) -> AttachmentResult:
        """Get an entity's attachment: its bytes (up to 1 MiB), with `format` "link" its name, type and size, or with
        `format` "text" a text, JSON or CSV attachment of any size as text: `lines` "A-B" ("A" reads to the end; line
        1 by default), at most 64 KB of whole lines, returned with the range read and the file's line_count. `name`
        picks one; without it, the only one.
        """
        if format_ not in {"bytes", "link", "text"}:
            msg = f"unknown attachment format: {format_!r}"
            raise InvalidArgumentError(msg, details={"argument": "format", "allowed": ["bytes", "link", "text"], "value": format_})
        if lines is not None and format_ != "text":
            msg = 'invalid_argument: lines reads a text attachment: pass format="text" with it'
            raise InvalidArgumentError(msg, details={"argument": "lines", "value": lines})
        visibility = base_visibility(current_call())
        address = self._address(ref, visibility)
        wire_ref = f"{address.type}/{address.id}"
        # An attachment is the entity's content: withheld with it (entity-sensitivity).
        node = self._graph.get_node(str(address))
        require_visible(node.sensitivity_eff if node is not None else 0, wire_ref, visibility)
        if format_ == "link":
            located = self._store.describe_attachment(address, name)
            return AttachmentResult(ref=wire_ref, name=located.name, media_type=located.media_type, size=located.size)
        if format_ == "text":
            return self._attachment_text(address, wire_ref, name, lines)
        # The spoke is not the agent wire: a job is bounded by the attachment store cap.
        limit = WIRE_BYTES_LIMIT if bound == "wire" else _MAX_ATTACHMENT_BYTES
        found = self._store.read_attachment(address, name, limit=limit)
        return AttachmentResult(ref=wire_ref, name=found.name, media_type=found.media_type, size=found.size, bytes=found.data)

    tools = (read, create, update, delete, write_distilled, attachment)

    # --- helpers ----------------------------------------------------------

    def _attachment_text(self, address: EntityURI, wire_ref: str, name: str | None, lines: str | None) -> AttachmentResult:
        """A window of a text attachment's lines. The whole file is read on the server, up to the
        store cap; only the window crosses the wire (attachment-text-reads)."""
        located = self._store.describe_attachment(address, name)
        if not is_text_media(located.media_type):
            msg = f"invalid_argument: {located.name} is {located.media_type}, not text"
            raise InvalidArgumentError(
                msg, hint='read it with format="bytes"', details={"argument": "format", "media_type": located.media_type}
            )
        found = self._store.read_attachment(address, located.name, limit=_MAX_ATTACHMENT_BYTES)
        try:
            text = found.data.decode("utf-8")
        except UnicodeDecodeError as exc:
            msg = f"invalid_argument: {located.name} does not decode as UTF-8"
            raise InvalidArgumentError(msg, hint='read it with format="bytes"', details={"argument": "format"}) from exc
        window, first, last, total = text_window(text, lines)
        return AttachmentResult(
            ref=wire_ref,
            name=found.name,
            media_type=found.media_type,
            size=found.size,
            text=window,
            lines=f"{first}-{last}",
            line_count=total,
        )

    def _kinds(self) -> set[str]:
        schemas = self._ontology.schemas
        inline = {f.node_kind for s in schemas.values() for f in s.fields if f.node_kind is not None}
        return {*schemas, *inline}

    def _address(self, ref: str, visibility: Visibility) -> EntityURI:
        return addressing.resolve(self._graph, ref, kinds=self._kinds(), argument="ref", visibility=visibility)

    def _parent(self, parent: str | None, visibility: Visibility) -> EntityURI | None:
        """The wire's ``parent`` (a ref or a name) as an address that exists."""
        if is_empty(parent) or parent is None:
            return None
        return addressing.resolve_existing(self._graph, parent, kinds=self._kinds(), argument="parent", visibility=visibility)

    def _refuse_lowering(self, current: Entity, sent: Mapping[str, Any], new_parent: EntityURI | None) -> None:
        """Refuse an agent's write that would lower ``current``'s sensitivity (design D11).

        Unmarking and marking lower are the owner's, from the CLI; so is a move to a parent
        that would leave the entity less sensitive than it is, unless its own mark keeps it
        as high. Raising is always allowed: without this, unmarking would be the way out.
        """
        ref = f"{current.type}/{current.id}"
        own = rank(parse_level(current.fields.get("sensitivity")))
        if "sensitivity" in sent:
            new_own = 0 if sent["sensitivity"] is None else rank(parse_level(sent["sensitivity"]) or "restricted")
            if new_own < own:
                raise _lowering(ref, own, new_own)
        if new_parent is not None and new_parent != current.parent:
            level = entity_level(current, self._ontology.schemas.get(current.type), self._graph)
            parent_node = self._graph.get_node(str(new_parent))
            kind = self._ontology.schemas.get(current.type)
            kept = max(
                own, rank(kind.sensitivity) if kind is not None else 0, parent_node.sensitivity_eff if parent_node is not None else 0
            )
            if kept < level:
                raise _lowering(ref, level, kept)

    def _refuse_input(self, kind: str, sent: Mapping[str, Any], resolution: Resolution, mentions: Sequence[Finding] = ()) -> None:
        """Refuse a write whose sent values do not fit their fields, with every finding at once:
        a wrong type, and a link naming nothing that can be found (write-values-fit-their-field),
        in a field or in the body (``mentions``).

        Over what the write sends only. The store still validates the whole entity after
        merging, at the severities a file is held to."""
        findings = [*self._validation.validate_input(kind, sent), *resolution.findings, *mentions]
        if findings:
            refuse_blocked(ValidationResult(severity="block", errors=tuple(findings)))

    def _unlink(self, source_uri: str, keys: Collection[str]) -> bool:
        """Turn each ``[[link]]`` in ``source_uri``'s body whose anchor is one of ``keys`` into its
        display text, and remove each such link from its fields. Whether anything changed.

        A field keeps no text in place of the link: text in a link field is a link by name,
        and it bound to the next entity created with that name (mcp-feedback r3 W1)."""
        address = parse_uri(source_uri)
        current = self._store.get(address)

        def plain(link: WikiLink) -> str:
            return link.display if resolution_key(link.anchor) in keys else link.text

        body = Markdown(current.body).replace_wikilinks(plain).text
        fields = _without_links(current.fields, keys)
        if not fields and body == current.body:
            return False
        self._store.save(address, fields=fields, body=body if body != current.body else None, force=True)
        return True

    def _refuse_emptied_required(self, by_source: Mapping[str, Collection[str]]) -> None:
        """Refuse a forced delete that would leave a required field of a referrer empty, before
        anything is written."""
        emptied: list[dict[str, str]] = []
        for source, keys in by_source.items():
            address = parse_uri(source)
            current = self._store.get(address)
            schema = self._schema(address.type)
            gone = {name for name, value in _without_links(current.fields, keys).items() if value is None}
            emptied += [{"ref": f"{address.type}/{address.id}", "field": f.name} for f in schema.fields if f.required and f.name in gone]
        if emptied:
            msg = f"required_link: deleting it would leave {len(emptied)} required field(s) empty"
            raise ReferencedRequiredError(
                msg,
                hint="point each field in details.emptied at another entity first",
                details={"emptied": emptied, "reason": "required_link"},
            )

    def _refuse_new_broken_links(
        self, address: EntityURI, current: Entity, sent: Mapping[str, Any], body: str, visibility: Visibility
    ) -> None:
        """Refuse an update whose body adds a ``[[…]]`` that binds to nothing (zero broken refs)."""
        own = _own_keys(address.type, address.id, {**current.fields, **sent})
        found = self._links.mention_findings(body, held=current.body, own=own, visibility=visibility)
        if found:
            refuse_blocked(ValidationResult(severity="block", errors=tuple(found)))

    def _keep_old_title(self, address: EntityURI, current: Entity, sent: dict[str, Any]) -> dict[str, Any]:
        """``sent`` with the old title added to ``aliases`` when the update renames an entity
        that a ``[[Old Title]]`` links to, so that link still binds: a rename never breaks one."""
        old = current.fields.get("title")
        new = sent.get("title")
        if not isinstance(old, str) or not isinstance(new, str) or resolution_key(old) == resolution_key(new):
            return sent
        key = resolution_key(old)
        if not any(e.origin == "wikilink" and resolution_key(e.text) == key for e in self._graph.backlinks(str(address))):
            return sent
        aliases = list(str_seq(sent.get("aliases", current.fields.get("aliases"))))
        if any(resolution_key(a) == key for a in aliases):
            return sent
        return {**sent, "aliases": [*aliases, old]}

    @contextlib.asynccontextmanager
    async def _refusal_carries_kind(self, kind: str) -> AsyncGenerator[None]:
        """A write refused for its fields leaves with ``details.kind``: the structure
        ``intro(kind=…)`` returns, so the caller corrects the write without another call
        (self-correcting-errors). Any other refusal is left as it is."""
        try:
            yield
        except (ValidationFailedError, LinkTargetKindError) as exc:
            findings = exc.details.get("findings")
            checks = {f.get("check") for f in findings if isinstance(f, dict)} if isinstance(findings, list) else set()
            if isinstance(exc, LinkTargetKindError) or checks & _FIELD_CHECKS:
                with contextlib.suppress(UnknownTypeError):
                    exc.details["kind"] = kind_structure(self._ontology, kind).model_dump(mode="json")
            raise

    def _first_create(self, type_: str, fingerprint: str, supplied_id: str | None) -> CreateResult | None:
        """The entity this create is a retry of, as the create's result; ``None`` to proceed.

        An explicit id that is taken by an entity with the same fingerprint is the same
        no-op (whenever it was made); taken by different content it is ``id_exists``.
        """
        if supplied_id is not None:
            existing = entity_ref(type_, supplied_id)
            node = self._graph.get_node(str(existing))
            if node is None:
                return None
            if node.create_fp == fingerprint:
                return _deduplicated(self._store.get(existing))
            msg = f"id_exists: {type_}/{supplied_id}"
            raise IdExistsError(msg, details={"ref": f"{type_}/{supplied_id}"})
        since = (datetime.now(UTC) - DEDUPE_WINDOW).replace(tzinfo=None)
        for uri in self._graph.created_with(type_, fingerprint, since=since):
            return _deduplicated(self._store.get(parse_uri(uri)))
        return None

    def _without_unchanged_defaults(self, ref: EntityURI, fields: dict[str, Any]) -> dict[str, Any]:
        """Drop a defaulted field sent back with its default value (04 §4.4).

        A read fills in the defaults the file leaves out, so an agent that edits one field
        and sends the fields back sends those too. Unchanged, they are no write — the
        effective value is the same either way — and the read sent back stays a no-op.
        """
        if not fields:
            return fields
        entity = self._store.get(ref)
        effective, defaulted = effective_fields(entity.fields, self._ontology.schemas.get(entity.type))
        same = {name for name in defaulted if name in fields and fields[name] == effective[name]}
        return {k: v for k, v in fields.items() if k not in same} if same else fields


# --- the wire mapping ----------------------------------------------------------------


def _fields_in(fields: Mapping[str, Any], *, argument: str) -> dict[str, Any]:
    """``fields`` as the store takes them; a server-owned key is refused, never dropped."""
    owned = sorted(SERVER_OWNED & set(fields))
    if owned:
        msg = f"server_owned_key: {owned} are written by the server, never as fields"
        raise ServerOwnedKeyError(msg, hint=f"leave {', '.join(owned)} out of `{argument}`", details={"keys": owned})
    return dict(fields)


def _patch_in(
    specs: Sequence[FieldSpec], fields: Mapping[str, Any] | None, add: Mapping[str, Any] | None, remove: Mapping[str, Any] | None
) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    """An update's ``fields``, ``add`` and ``remove``, each refused for a server-owned key, and
    ``add``/``remove`` for naming anything but a set."""
    given = _fields_in(fields or {}, argument="fields")
    adding = _fields_in(add or {}, argument="add")
    removing = _fields_in(remove or {}, argument="remove")
    _refuse_members_outside_sets(specs, adding, argument="add")
    _refuse_members_outside_sets(specs, removing, argument="remove")
    return given, adding, removing


def _refuse_members_outside_sets(specs: Sequence[FieldSpec], doc: Mapping[str, Any], *, argument: str, path: str = "") -> None:
    """Refuse ``add``/``remove`` naming a field that is not a set, or a set's members not as a list."""
    for name, value in doc.items():
        spec = next((s for s in specs if s.name == name), None)
        where = f"{path}{name}"
        if spec is not None and spec.is_set and isinstance(value, list):
            continue
        if spec is not None and spec.type == "object" and spec.fields and isinstance(value, Mapping):
            _refuse_members_outside_sets(spec.fields, cast("Mapping[str, Any]", value), argument=argument, path=f"{where}.")
            continue
        if spec is not None and spec.is_set:
            msg = f"invalid_argument: `{argument}` takes {where}'s members as a list"
            raise InvalidArgumentError(msg, hint=f'{argument}={{"{name}": [<member>, …]}}', details={"argument": argument, "field": where})
        msg = f"invalid_argument: {where} is not a set, so `{argument}` cannot change it"
        raise InvalidArgumentError(
            msg, hint=f'set it with fields={{"{where}": <value>}}; null removes it', details={"argument": argument, "field": where}
        )


def _refuse_sets_in_fields(
    specs: Sequence[FieldSpec], held: Mapping[str, Any], sent: Mapping[str, Any], kinds: Collection[str], path: str = ""
) -> dict[str, Any]:
    """``sent`` without each set sent back exactly as ``held`` holds it; any other value for a
    set, at any depth, is refused: `fields` never replaces a set (fields-sets)."""
    out = dict(sent)
    for name, value in sent.items():
        spec = next((s for s in specs if s.name == name), None)
        if spec is None or value is None:
            continue
        where = f"{path}{name}"
        stored = held.get(name)
        if spec.is_set:
            if _same_set(stored, value, spec, kinds):
                del out[name]
                continue
            msg = f"invalid_argument: {where} is a set: `fields` would replace its members"
            raise InvalidArgumentError(
                msg,
                hint=f'add members with add={{"{name}": [...]}}, drop them with remove={{"{name}": [...]}}; nested sets nest the same way',
                details={"argument": "fields", "field": where},
            )
        if spec.type == "object" and spec.fields and isinstance(value, Mapping):
            inner = cast("Mapping[str, Any]", stored) if isinstance(stored, Mapping) else {}
            kept = _refuse_sets_in_fields(spec.fields, inner, cast("Mapping[str, Any]", value), kinds, path=f"{where}.")
            if kept:
                out[name] = kept
            else:
                del out[name]
    return out


def _same_set(stored: object, sent: object, spec: FieldSpec, kinds: Collection[str]) -> bool:
    held: list[Any] = cast("list[Any]", stored) if isinstance(stored, list) else []
    given: list[Any] | None = cast("list[Any]", sent) if isinstance(sent, list) else None
    if given is None or len(held) != len(given):
        return False
    return all(any(same_member(h, g, spec, kinds) for h in held) for g in given)


def _without_nulls(fields: Mapping[str, Any]) -> dict[str, Any]:
    """``fields`` with every ``None`` dropped, at every depth: a null removes, it is no value to check."""
    return {k: _without_nulls(cast("Mapping[str, Any]", v)) if isinstance(v, Mapping) else v for k, v in fields.items() if v is not None}


def _members(
    specs: Sequence[FieldSpec], fields: Mapping[str, Any], doc: Mapping[str, Any], kinds: Collection[str], path: str = ""
) -> dict[str, list[str]]:
    """Each set ``doc`` names, by dotted path, with its members after the write."""
    out: dict[str, list[str]] = {}
    for name, value in doc.items():
        spec = next((s for s in specs if s.name == name), None)
        if spec is None:
            continue
        held = fields.get(name)
        if spec.is_set:
            items: list[Any] = cast("list[Any]", held) if isinstance(held, list) else []
            out[f"{path}{name}"] = [member_label(m, spec, kinds) for m in items]
        elif isinstance(value, Mapping):
            inner = cast("Mapping[str, Any]", held) if isinstance(held, Mapping) else {}
            out.update(_members(spec.fields or (), inner, cast("Mapping[str, Any]", value), kinds, path=f"{path}{name}."))
    return out


def _projection(raw: Mapping[str, Any]) -> Projection:
    """A job's projection state, as the store records it."""
    found = projection_of(raw.get("status"), raw)
    if found is None:
        msg = f"invalid_argument: projection status {raw.get('status')!r} is not pending, done or failed"
        raise InvalidArgumentError(msg, details={"argument": "projection", "allowed": ["pending", "done", "failed"]})
    return found


def _body_change(body: str | None, edits: list[BodyEdit] | None, version: str) -> tuple[list[Edit] | None, bool]:
    """An update's body arguments checked: its edits as tuples, and whether its version came from
    a read that did not show the whole body (update-edits-body)."""
    reject_double_escaped(body)
    if edits is not None and body is not None:
        msg = "invalid_argument: send edits or body, not both"
        raise InvalidArgumentError(msg, details={"argument": "edits"})
    changes = [(e.old_string, e.new_string, e.replace_all) for e in map(_edit_of, edits)] if edits is not None else None
    for _, new, _ in changes or ():
        reject_double_escaped(new)
    _, part = split_partial(version)
    if part and body is not None:
        msg = "invalid_argument: this version is from a read that did not show the whole body, so body would delete the rest"
        raise InvalidArgumentError(
            msg,
            hint="change the body with edits, or read with section='*' and send its version with body",
            details={"argument": "body", "reason": "partial_read"},
        )
    return changes, part


def _via(edge_type: str) -> str:
    """Where a link to an entity sits: ``body`` for a ``[[mention]]``, ``field:<name>`` for a link field."""
    return "body" if edge_type == "mention" else f"field:{edge_type}"


def _refuse_line_break(title: str | None) -> None:
    """A title is one line: a raw newline broke one-line displays and frontmatter readers (r3 W8)."""
    if title is not None and ("\n" in title or "\r" in title):
        msg = "invalid_argument: a title is one line; put the rest in the body"
        raise InvalidArgumentError(msg, details={"argument": "title", "value": title})


def _links_to(value: Any, keys: Collection[str]) -> bool:
    """Whether a field value is a link to one of ``keys``: a stored :class:`Link`, or text written as ``[[link]]``."""
    if isinstance(value, Link):
        return resolution_key(value.anchor) in keys
    return isinstance(value, str) and (link := parse_one(value)) is not None and resolution_key(link.anchor) in keys


def _without_links(fields: Mapping[str, Any], keys: Collection[str]) -> dict[str, Any]:
    """The fields that change when every ``[[link]]`` to one of ``keys`` is removed: a list
    that keeps other values, and ``None`` for a field left with nothing."""
    changed: dict[str, Any] = {}
    for name, value in fields.items():
        if isinstance(value, list):
            kept = [v for v in cast("list[Any]", value) if not _links_to(v, keys)]
            if len(kept) != len(value):
                changed[name] = kept or None
        elif _links_to(value, keys):
            changed[name] = None
    return changed


def _own_keys(type_: str, id_: str | None, fields: Mapping[str, Any]) -> frozenset[str]:
    """The resolution keys an entity being written answers to: a link in its own body to
    itself binds before the write indexes it."""
    names = [fields.get("title"), *str_seq(fields.get("aliases")), *((id_, f"{type_}/{id_}") if id_ else ())]
    return frozenset(resolution_key(str(n)) for n in names if n)


def _edit_of(edit: BodyEdit | Mapping[str, Any]) -> BodyEdit:
    """``edit`` as the model: a job calling the verb in-process may hand the mapping the wire
    would have validated."""
    return BodyEdit.model_validate(edit) if isinstance(edit, Mapping) else edit


def _attach_of(attach: Attach | Mapping[str, Any] | None) -> Attach | None:
    """``attach`` as the model: a job calling the verb in-process may hand the mapping the
    wire would have validated."""
    return Attach.model_validate(attach) if isinstance(attach, Mapping) else attach


def _ref_text(address: EntityURI | None) -> str | None:
    return None if address is None else f"{address.type}/{address.id}"


def _require_version(entity: Entity, version: str, *, force: bool) -> None:
    """Refuse a write whose ``version`` is not the entity's current one (optimistic-concurrency)."""
    actual = _version(entity)
    if force or actual == version:
        return
    msg = f"version_conflict: {entity.type}/{entity.id} is at another version"
    err = VersionConflictError(msg, details={"expected": version, "actual": actual})
    err.current = entity
    raise err


def _lowering(ref: str, was: int, now: int) -> SensitivityLowerError:
    names = ("normal", "private", "restricted")
    msg = f"sensitivity_lower: {ref} would go from {names[was]} to {names[now]}"
    return SensitivityLowerError(msg, details={"ref": ref, "from": names[was], "to": names[now]})


def _version(entity: Entity) -> str:
    return entity.meta.version if entity.meta is not None else ""


def _deduplicated(entity: Entity) -> CreateResult:
    ref = f"{entity.type}/{entity.id}"
    return CreateResult(
        ref=ref,
        version=_version(entity),
        changed=False,
        warnings=[f"deduplicated: an identical create made {ref} moments ago; this is that entity"],
    )


@contextlib.contextmanager
def _attach_arguments() -> Generator[None]:
    """An attach refusal names the wire's ``attach.*`` member, not the store's argument."""
    try:
        yield
    except (InvalidArgumentError, SecretFileNameError) as exc:
        argument = exc.details.get("argument")
        if isinstance(argument, str) and argument in _ATTACH_ARGUMENTS:
            exc.details["argument"] = _ATTACH_ARGUMENTS[argument]
        raise


__all__ = ["DEDUPE_WINDOW", "EntityRouter"]
