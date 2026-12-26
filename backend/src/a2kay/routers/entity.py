"""EntityRouter — the entity verbs over :class:`~a2kay.services.entity.store.EntityStore`.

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

import asyncio
from typing import TYPE_CHECKING, Annotated, Literal, cast, overload

from lean_wire import is_empty
from pydantic import Field

from a2kay.core.attachments import WIRE_BYTES_LIMIT, is_text_media, projection_name, text_window
from a2kay.core.call_context import base_visibility, current_call
from a2kay.core.entity import AttachmentProjection
from a2kay.core.lean_reply import wire_json
from a2kay.core.sensitivity import require_visible
from a2kay.core.typed_errors import (
    A2KayError,
    InvalidArgumentError,
    ReplyTooLargeError,
)
from a2kay.routers import _base as verb
from a2kay.routers import entity_batch, read_batch
from a2kay.routers._entity_helpers import reject_double_escaped
from a2kay.routers.entity_split import EntitySplits
from a2kay.routers.entity_support import (
    SPOKE,
    forward,
    refusal,
    version_of,
)
from a2kay.services.action_source import section_line_keys
from a2kay.services.audit.middleware import audited
from a2kay.services.consent import note_exposed, visibility_for
from a2kay.services.entity.view import entity_view
from a2kay.services.files.store import VaultEntityStore
from a2kay.services.links.resolution import LinkResolver
from a2kay.services.validation import ValidationService
from a2kay.vaultfiles.attachments import _MAX_ATTACHMENT_BYTES
from a2kay.wire.models import (
    AttachmentResult,
    EntityRead,
    ItemRefusal,
    ReadBatchResult,
    Sensitive,
    WriteResult,
)

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence
    from pathlib import Path

    from a2kay.core.events import ChangeEventBus
    from a2kay.core.sensitivity import Visibility
    from a2kay.core.uri import EntityURI
    from a2kay.core.write_scope import WriteScope
    from a2kay.services.entity.store import AttachmentRef, EntityStore
    from a2kay.services.graph.store import GraphReads, GraphStore
    from a2kay.services.indexes import SearchWriter
    from a2kay.services.ontology_store import OntologyStore
    from a2kay.services.search.retrieval import Retrieval


class EntityRouter(EntitySplits):
    """Entities: create, read, change and delete them, and the files they hold."""

    slug = "entity"
    group_description = "Entities: create, read, change and delete them, and the files they hold."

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
        retrieval: Retrieval | None = None,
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
        # The near matches a create of a `novelty` kind returns (ADR 0055); without one, the
        # name tier alone, from the graph.
        self._retrieval = retrieval

    @overload
    async def read(
        self,
        *,
        ref: str,
        section: str | None = None,
        aspect: str | None = None,
        outline: bool = False,
        full: bool = False,
        sensitive: Sensitive | None = None,
        refs: None = None,
    ) -> EntityRead: ...
    @overload
    async def read(
        self,
        *,
        refs: list[str | dict[str, object]],
        ref: str | None = None,
        section: str | None = None,
        aspect: str | None = None,
        outline: bool = False,
        full: bool = False,
        sensitive: Sensitive | None = None,
    ) -> ReadBatchResult: ...
    @verb.read(name="entity_read")
    @audited("entity.read")
    async def read(
        self,
        *,
        ref: str | None = None,
        section: str | None = None,
        aspect: str | None = None,
        outline: bool = False,
        full: Annotated[bool, Field(description="The whole body, whatever its size (the owner API only).")] = False,
        sensitive: Sensitive | None = None,
        refs: list[str | dict[str, object]] | None = None,
    ) -> EntityRead | ReadBatchResult:
        """Read one entity by `ref` (`type/id`, a name or a handle "ADR 0007"): title, handle, ancestors, fields (links as
        {ref, title}, defaults filled), body, meta (its version goes to `update`) and up to 20 links in and out
        (cells escape as find's; links_cut: rows left out); more with `find(backlinks_of=…, edge=…)`. Past 12 KB the body is its
        opening and an outline of the sections (TSV: heading, level, chars, id if not the slug). `section=<heading or id>` returns
        that part alone, with ref, title and version; "*" is everything. `aspect=<name>` returns a plugin's fields (named in meta)
        alone; "*"
        has every one. `outline=true` returns the body's lines, chars and outline, not the body. A part read has a
        `~part` version: good for any update but a whole `body`. Private and restricted content is withheld; `sensitive` opts in.
        `refs` (up to 20 refs or {ref, section, aspect, outline, sensitive}): one result per ref, in order, a bad or
        withheld one refusing itself; keys beside it default every ref, an item's own win.
        """
        if full and (refs is not None or outline or section is not None or aspect is not None):
            msg = "invalid_argument: full is the whole body of one plain read: send it with a `ref` alone"
            raise InvalidArgumentError(msg, details={"argument": "full"})
        if refs is not None:
            # An empty value is no default (one notion of absence, once, here); the options default every ref.
            sent = {"ref": ref, "section": section, "aspect": aspect, "outline": outline or None, "sensitive": sensitive}
            return await self._read_each(refs, {k: v for k, v in sent.items() if not is_empty(v)})
        if ref is None:
            msg = "invalid_argument: read takes a `ref`, or `refs`"
            raise InvalidArgumentError(msg, details={"argument": "ref"})
        if outline and (section is not None or aspect is not None):
            msg = "invalid_argument: an outline describes the whole body; read a section or an aspect without it"
            raise InvalidArgumentError(
                msg, details={"argument": "outline", "reason": "with_section" if section is not None else "with_aspect"}
            )
        visibility = await visibility_for(sensitive)
        address = self._address(ref, visibility)
        entity = self._store.get(address)
        schema = self._ontology.schemas.get(entity.type)
        if aspect is not None:
            self._require_aspect(entity.type, aspect, section)
        view = entity_view(
            entity,
            schema,
            self._graph,
            section=section,
            aspect=aspect,
            installed=self._ontology.installed_plugins(),
            outline=outline,
            full=full,
            visibility=visibility,
            line_keys=lambda anchor: self._line_keys(anchor, visibility),
        )
        # The entity's own level, and the level of each sensitive field the read showed.
        shown = [f.sensitivity for f in (schema.fields if schema is not None else ()) if f.sensitivity and f.name in view.fields]
        note_exposed([(view.ref, view.sensitivity), *((view.ref, level) for level in shown)])
        return view

    def _line_keys(self, anchor: str, visibility: Visibility) -> frozenset[str]:
        """The keys of the lines a conversation's Action items section holds now (what a task's origin is checked against)."""
        conversation = self._store.get(self._address(anchor, visibility))
        heading = self._schema(conversation.type).action_items
        return section_line_keys(conversation.body, heading) if heading is not None else frozenset()

    async def _read_each(self, refs: Sequence[object], defaults: Mapping[str, object]) -> ReadBatchResult:
        """``read(refs=…)``: each ref an ordinary read of its own, one after another (ADR 0074). A refused
        ref refuses only itself; a private or restricted one is withheld as a single read withholds it. The
        reads see the vault as it is when each runs (no snapshot across refs). Once the results total
        ``REPLY_BYTES`` the refs left are refused unread, so the reply stays a size a client can hold."""
        planned = read_batch.plan(refs, defaults)
        outcomes: list[EntityRead | ItemRefusal] = []
        sent = 0
        stopped: ItemRefusal | None = None
        for each in planned:
            await asyncio.sleep(0)  # a read is a store read on the loop: give it a turn between refs
            if each.refusal is not None:
                outcomes.append(refusal(each.refusal, details=True))
                continue
            if sent > read_batch.REPLY_BYTES:
                if stopped is None:
                    read = sum(isinstance(o, EntityRead) for o in outcomes)
                    left = sum(e.refusal is None for e in planned[each.index :])
                    msg = f"reply_too_large: the {read} refs read are over {read_batch.REPLY_BYTES} bytes; {left} were not read"
                    stopped = refusal(ReplyTooLargeError(msg, details={"read": read, "left": left}), details=True)
                outcomes.append(stopped)
                continue
            try:
                result = cast("EntityRead", await forward(self.read, each.args))
            except A2KayError as exc:
                outcomes.append(refusal(entity_batch.pointed(exc, f"refs[{each.index}]"), details=True))
                continue
            sent += len(wire_json(result.model_dump(mode="json")).encode())
            outcomes.append(result)
        return ReadBatchResult(results=outcomes)

    def _require_aspect(self, kind: str, aspect: str, section: str | None) -> None:
        """Refuse an ``aspect`` that does not attach to ``kind`` (naming the ones that do) or that comes with a ``section``."""
        if section is not None:
            msg = "invalid_argument: read an aspect or a section, not both"
            raise InvalidArgumentError(msg, details={"argument": "aspect", "reason": "with_section"})
        allowed = [a.name for a in self._ontology.aspects_for(kind)]
        if aspect not in allowed:
            msg = f"invalid_argument: {aspect!r} is no aspect of a {kind}"
            hint = f"aspects of a {kind}: {', '.join(allowed)}" if allowed else f"a {kind} has no aspects"
            raise InvalidArgumentError(msg, hint=hint, details={"argument": "aspect", "value": aspect, "allowed": allowed})

    @verb.write(name="entity_write_distilled", surfaces=SPOKE, destructive=True, idempotent=True)
    @audited("entity.write_distilled")
    async def write_distilled(self, *, ref: str, body: str, fields: dict[str, object] | None = None) -> WriteResult:
        """Write an entity's ``*.distilled.md`` overlay sibling (distilled-overlay).

        The overlay is a regen target (ADR 0037), not an entity: it is anchored on an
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
        return WriteResult(ref=address.anchor, version=overlay.version, changed=True)

    @verb.write(name="entity_write_projection", surfaces=SPOKE, destructive=True, idempotent=True)
    @audited("entity.write_projection")
    async def write_projection(
        self,
        *,
        ref: str,
        name: str,
        sha256: str | None,
        status: Literal["done", "failed"],
        text: str | None = None,
        engine: str | None = None,
        fidelity: str | None = None,
        lost: list[str] | None = None,
        reason: str | None = None,
    ) -> WriteResult:
        """Write attachment ``name``'s projection beside it and record it on its manifest entry (ADR 0054).

        The projection job's verb, never an agent's: a projection is server-written. ``sha256`` is the
        hash the entry recorded for the bytes converted (``None`` for one recorded before hashes); an
        entry that holds other bytes by now is left alone
        (``changed: false``), and the job's next run converts the new ones. ``text`` is the Markdown of
        a ``done`` projection. Like ``write_distilled`` it publishes no change event, so a job triggered
        by writes is never re-fired by its own output; the entity is re-indexed, so the projection is
        found by search under the entity.
        """
        address = self._address(ref, base_visibility(current_call()))
        written = text if status == "done" else None
        mirror = AttachmentProjection(
            status=status,
            file=projection_name(name) if written is not None else None,
            engine=engine,
            fidelity=fidelity,
            lost=lost or None,
            reason=reason,
        )
        async with self._store.write():
            changed = self._store.record_projection(address, name, sha256=sha256, projection=mirror, text=written)
            entity = self._store.get(address)
        return WriteResult(ref=address.anchor, version=version_of(entity), changed=changed)

    @verb.read(name="entity_attachment")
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
        """Get an entity's attachment: its bytes (URL-safe base64, up to 1 MiB), with `format` "link" its name, type and size, or with
        `format` "text" a text file, or a PDF, deck or page as its Markdown projection: `lines` "A-B" ("A" reads to the
        end; line 1 by default), at most 64 KB of whole lines, with the range read and the line_count. `name` picks
        one; without it, the only one.
        """
        if format_ not in {"bytes", "link", "text"}:
            msg = f"unknown attachment format: {format_!r}"
            raise InvalidArgumentError(msg, details={"argument": "format", "allowed": ["bytes", "link", "text"], "value": format_})
        if lines is not None and format_ != "text":
            msg = 'invalid_argument: lines reads a text attachment: pass format="text" with it'
            raise InvalidArgumentError(msg, details={"argument": "lines", "value": lines})
        visibility = base_visibility(current_call())
        address = self._address(ref, visibility)
        wire_ref = address.anchor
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

    def _attachment_text(self, address: EntityURI, wire_ref: str, name: str | None, lines: str | None) -> AttachmentResult:
        """A window of a text attachment's lines, or of a binary's projection (ADR 0054). The whole
        file is read on the server, up to the store cap; only the window crosses the wire
        (attachment-text-reads)."""
        located = self._store.describe_attachment(address, name)
        mirror = self._projection_of(address, located.name)
        if mirror is not None and (mirror.status != "none" or not is_text_media(located.media_type)):
            return self._projection_text(address, wire_ref, located, mirror, lines)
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

    def _projection_of(self, address: EntityURI, name: str) -> AttachmentProjection | None:
        meta = self._store.get(address).meta
        entry = next((a for a in meta.attachments if a.name == name), None) if meta is not None else None
        return entry.projection if entry is not None else None

    def _projection_text(
        self, address: EntityURI, wire_ref: str, located: AttachmentRef, mirror: AttachmentProjection, lines: str | None
    ) -> AttachmentResult:
        """A window of a binary attachment's projection, or why there is none to read yet."""
        if mirror.status != "done" or mirror.file is None:
            reason = {"pending": "is not projected yet", "failed": "could not be converted", "none": "has no converter"}[mirror.status]
            msg = f"invalid_argument: {located.name} {reason}, so it has no text yet" + (f" ({mirror.reason})" if mirror.reason else "")
            hint = (
                "the projection job converts it shortly; read it again later"
                if mirror.status == "pending"
                else 'read it with format="bytes"'
            )
            details: dict[str, object] = {"argument": "format", "ref": wire_ref, "name": located.name, "projection": mirror.status}
            raise InvalidArgumentError(msg, hint=hint, details=details)
        text = self._store.read_projection(address, located.name)
        window, first, last, total = text_window(text, lines)
        return AttachmentResult(
            ref=wire_ref,
            name=located.name,
            media_type=located.media_type,
            size=located.size,
            text=window,
            lines=f"{first}-{last}",
            line_count=total,
            projection=mirror.file,
        )


__all__ = ["EntityRouter"]
