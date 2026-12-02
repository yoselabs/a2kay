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
import contextlib
import hashlib
from contextvars import ContextVar
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Annotated, Any, Literal, cast, overload

from any_markdown import Markdown, WikiLink, parse_one
from lean_wire import is_empty
from pydantic import Field, ValidationError

from a2kay.core import conversation_split
from a2kay.core import transcript as transcripts
from a2kay.core.action_items import ReviewDecision
from a2kay.core.attachments import WIRE_BYTES_LIMIT, is_text_media, projection_name, text_window
from a2kay.core.body_edits import apply_edits
from a2kay.core.call_context import CLI_PRINCIPAL, base_visibility, current_call, is_job
from a2kay.core.entity import AttachmentProjection, parse_timestamp
from a2kay.core.events import ChangeEventBus, publish_change
from a2kay.core.fingerprint import create_fingerprint
from a2kay.core.lean_reply import wire_json
from a2kay.core.link import Link
from a2kay.core.lists import ITEM_KIND
from a2kay.core.sensitivity import parse_level, rank, require_visible
from a2kay.core.typed_errors import (
    A2KayError,
    ConflictError,
    DependencyFailedError,
    IdExistsError,
    InvalidArgumentError,
    LinkTargetKindError,
    ReferencedRequiredError,
    ReplyTooLargeError,
    SecretFileNameError,
    SensitivityLowerError,
    TrustRaiseError,
    ValidationFailedError,
    VersionConflictError,
)
from a2kay.core.uri import parse as parse_uri
from a2kay.core.uri import ref as entity_ref
from a2kay.core.uri import resolution_key
from a2kay.core.vault_config import ROOT_KIND, read_vault_config
from a2kay.core.version import partial, unseal
from a2kay.core.write_plan import create_fields, members, own_keys, plan_update
from a2kay.routers import _base as verb
from a2kay.routers import entity_batch, read_batch
from a2kay.routers._entity_helpers import EntityHelpers, reject_double_escaped
from a2kay.routers.entity_args import CreateArgs, Patch, attach_of, body_change, create_args, patch_args, replace_sets, split_title
from a2kay.services import addressing, task_trust
from a2kay.services.action_review import review_action
from a2kay.services.action_source import section_line_keys
from a2kay.services.audit.middleware import audited
from a2kay.services.consent import note_exposed, visibility_for
from a2kay.services.content_checks import (
    alias_clashes,
    body_digest,
    intended_shadows,
    names_of,
    normalized_title,
    plain_quotes,
    shadow_clashes,
    stranded_labels,
    twin_findings,
)
from a2kay.services.conversation_twins import refuse_narrowing, refuse_overlap, require_time, span_of, twin_warnings
from a2kay.services.discovery.sections import field_definition, required_when
from a2kay.services.entity.store import refuse_blocked
from a2kay.services.entity.view import entity_level, entity_view, made_links
from a2kay.services.files import attachments as attach_rules
from a2kay.services.files.attachments import _MAX_ATTACHMENT_BYTES
from a2kay.services.files.body_file import read_body_file
from a2kay.services.files.store import VaultEntityStore
from a2kay.services.graph.store import CONTAINED_IN
from a2kay.services.links.resolution import LinkResolver, Resolution, unresolved_mentions
from a2kay.services.new_entity_hints import new_entity_warnings
from a2kay.services.retired_fields import refuse_retired_fields
from a2kay.services.search.novelty import candidates as near_matches
from a2kay.services.validation import Finding, ValidationResult, ValidationService, basis_findings
from a2kay.wire.models import (
    ActionReview,
    ActionReviewResult,
    Attach,
    AttachmentResult,
    BodyEdit,
    BodyFile,
    ChangeBatchResult,
    CreateBatchResult,
    CreateResult,
    DeleteResult,
    EntityRead,
    ItemRefusal,
    ReadBatchResult,
    RefTitle,
    Sensitive,
    SplitPart,
    SplitResult,
    WriteResult,
)

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator, Awaitable, Callable, Collection, Generator, Mapping, Sequence
    from pathlib import Path

    from a2kay.core.entity import Entity
    from a2kay.core.sensitivity import Visibility
    from a2kay.core.uri import EntityURI
    from a2kay.core.write_scope import WriteScope
    from a2kay.services.entity.store import AttachmentRef, EntityStore
    from a2kay.services.graph.store import GraphReads, GraphStore
    from a2kay.services.indexes import SearchWriter
    from a2kay.services.ontology_store import OntologyStore
    from a2kay.services.search.retrieval import Retrieval


# CLI + internal-spoke surface: off the agent MCP surface, but on the HTTP ``api``
# surface so in-process loopback jobs (ADR-0029) can invoke it over the internal spoke.
#: The refs the batch call in flight has written so far: its siblings, never near matches of one another (a2kay-ba8o.15).
_SIBLINGS: ContextVar[frozenset[str]] = ContextVar("a2kay_batch_siblings", default=frozenset())
_SPOKE: tuple[verb.Surface, ...] = ("cli", "api")

#: The wire's `attach` member names, by the argument name the store reports.
_ATTACH_ARGUMENTS = {"file_path": "attach.local_file", "name": "attach.name", "media_type": "attach.media_type"}


class EntityRouter(EntityHelpers, verb.Router):
    """Entities: create, read, change and delete them, and the files they hold."""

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

    # --- reads ------------------------------------------------------------

    @overload
    async def read(
        self,
        *,
        ref: str,
        section: str | None = None,
        aspect: str | None = None,
        outline: bool = False,
        sensitive: Sensitive | None = None,
        refs: None = None,
    ) -> EntityRead: ...
    @overload
    async def read(
        self,
        *,
        refs: list[str | dict[str, Any]],
        ref: str | None = None,
        section: str | None = None,
        aspect: str | None = None,
        outline: bool = False,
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
        sensitive: Sensitive | None = None,
        refs: list[str | dict[str, Any]] | None = None,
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

    async def _read_each(self, refs: Sequence[object], defaults: Mapping[str, Any]) -> ReadBatchResult:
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
                outcomes.append(_refusal(each.refusal, details=True))
                continue
            if sent > read_batch.REPLY_BYTES:
                if stopped is None:
                    read = sum(isinstance(o, EntityRead) for o in outcomes)
                    left = sum(e.refusal is None for e in planned[each.index :])
                    msg = f"reply_too_large: the {read} refs read are over {read_batch.REPLY_BYTES} bytes; {left} were not read"
                    stopped = _refusal(ReplyTooLargeError(msg, details={"read": read, "left": left}), details=True)
                outcomes.append(stopped)
                continue
            try:
                result = cast("EntityRead", await self.read(**each.args))
            except A2KayError as exc:
                outcomes.append(_refusal(entity_batch.pointed(exc, f"refs[{each.index}]"), details=True))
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

    # --- writes -----------------------------------------------------------

    @overload
    async def create(
        self,
        *,
        type_: str,
        title: str | None = None,
        id_: str | None = None,
        parent: str | None = None,
        fields: dict[str, Any] | None = None,
        body: str | None = None,
        attach: Attach | str | None = None,
        body_file: BodyFile | str | None = None,
        transcript: str | None = None,
        candidates: bool = True,
        validate_only: bool = False,
    ) -> CreateResult: ...
    @overload
    async def create(
        self,
        *,
        items: list[dict[str, Any]],
        type_: str | None = None,
        parent: str | None = None,
        fields: dict[str, Any] | None = None,
        attach: Attach | str | None = None,
        candidates: bool = True,
        validate_only: bool = False,
    ) -> CreateBatchResult: ...
    @verb.write(name="entity_create", destructive=False, idempotent=False)
    @audited("entity.create")
    async def create(
        self,
        *,
        type_: Annotated[str | None, Field(alias="type")] = None,
        title: str | None = None,
        id_: Annotated[str | None, Field(alias="id")] = None,
        parent: str | None = None,
        fields: dict[str, Any] | None = None,
        body: str | None = None,
        attach: Attach | str | None = None,
        body_file: BodyFile | str | None = None,
        transcript: str | None = None,
        items: list[dict[str, Any]] | None = None,
        candidates: bool = True,
        validate_only: bool = False,
    ) -> CreateResult | CreateBatchResult:
        """Create an entity of `type` titled `title`. Omit `id` to have one minted. `parent` and link fields take
        `type/id`, a name, or a handle ("ADR 0007": the parent's own first); one not created yet waits. A kind that
        expects a body is refused without one. `body_file` reads it from a text file in the vault or an attach folder
        (`strip_front_matter` drops its `---` block); body_sha256 is then the stored body's. A `[[type/id|label]]` label
        is the target's title, alias or handle, never its kind, status or source. An identical create returns the first. Many in
        one commit: `items` (up to 100 creates),
        and `type`, `parent`, `fields`, `attach` beside them are every item's default (an item's own win). A
        repeat-watching kind returns `candidates` when close ones exist, else a count and the nearest;
        `candidates=false` drops them. An item with ref_as "x" is "$x" in the others' parent, fields and body. Returns
        each item's result or refusal, in order with ref_as; not atomic (a refusal blocks dependents).
        A conversation takes `transcript` text; one overlapping another of its channel and thread is a conflict: update that.
        `validate_only` runs every check and writes nothing: the result a write would give, marked validate_only.
        """
        if items is not None:
            shared = {"type": type_, "parent": parent, "fields": fields, "attach": attach}
            return await self._create_batch(
                items,
                {k: v for k, v in shared.items() if not is_empty(v)},
                single=(title, id_, body, body_file, transcript),
                candidates=candidates,
                validate_only=validate_only,
            )
        title, fields = split_title(title, fields)
        if type_ is None or title is None:
            msg = "invalid_argument: create takes `type` and `title`, or `items`"
            raise InvalidArgumentError(msg, details={"argument": "type" if type_ is None else "title"})
        args = create_args(title=title, id_=id_, fields=fields, body=body, attach=attach, body_file=body_file, transcript=transcript)
        refuse_retired_fields(self._ontology.schemas.get(type_), args.fields)
        transcripts.refuse_other_kind(type_, args.transcript, argument="transcript")
        body = self._read_body_file(args.body_file) if args.body_file is not None else body
        # Once, here: the dedupe fingerprint, the mention check and the store all see the text that will be stored.
        body = plain_quotes(body) if body is not None else None
        visibility = base_visibility(current_call())
        sent = task_trust.filed_by_job(
            current_call(), type_, create_fields(self._schema(type_), title, args.fields, now=datetime.now(UTC)), args.fields
        )
        if type_ == transcripts.KIND:
            sent = require_time(sent, supplied_id=args.supplied_id)
        # A parent that an earlier item of this validated batch would create does not exist yet: nothing to check it against.
        unwritten = validate_only and parent in _SIBLINGS.get()
        parent_ref = self._under_root(type_, args.supplied_id, None if unwritten else self._parent(parent, visibility))
        scope = self._writing_scope(parent_ref)
        # Read and checked before anything is written: a refused attach used to leave the
        # entity behind, and every retry another (attach-allowlist r6).
        staged = self._stage(args.attach, type_) if args.attach is not None else None
        async with self._store.write(), self._refusal_carries_kind(type_):
            self._check_composition_or_raise(child_type=type_, parent_ref=_ref_text(parent_ref))
            own = own_keys(type_, args.supplied_id, sent)
            mentions = self._links.mention_findings(body or "", held="", own=own, visibility=visibility, scope=scope)
            resolution = self._admit(
                type_, sent, visibility=visibility, mentions=mentions, under=self._list_above(type_, parent_ref), scope=scope
            )
            attach_sha = [hashlib.sha256(staged[0]).hexdigest()] if staged is not None else []
            if args.transcript is not None:
                attach_sha.append(hashlib.sha256(args.transcript.encode()).hexdigest())
            fingerprint = create_fingerprint(type_, _ref_text(parent_ref), resolution.fields, body, attach_sha)
            first = self._first_create(type_, fingerprint, args.supplied_id)
            if first is not None:
                first = first.model_copy(update={"validate_only": True}) if validate_only else first
                return first.model_copy(update={"body_sha256": _sha256(body)}) if args.body_file is not None else first
            if type_ == transcripts.KIND:
                refuse_overlap(resolution.fields, self._graph, visibility=visibility)
            self._refuse_name_clashes(type_, None, title=title, fields=resolution.fields, parent=parent_ref, visibility=visibility)
            entity, emitted, earned = self._apply_create(
                type_, args, parent_ref, resolution.fields, body=body, staged=staged, dry_run=validate_only
            )
            if validate_only:
                return _previewed_create(entity, [*resolution.waits, *earned], _SIBLINGS.get())
            mentions_left = unresolved_mentions(self._graph, str(entity.ref), visibility=visibility)
            # After the write, never instead of it: the server does not merge (ADR 0055).
            near = near_matches(entity, self._schema(type_), self._graph, self._retrieval, visibility=visibility, skip=_SIBLINGS.get())
        publish_change(self._events, entity.ref, "created", instance=self._instance)
        return CreateResult(
            ref=entity.ref.anchor,
            version=_version(entity),
            changed=True,
            emitted=emitted,
            links=made_links(self._graph, str(entity.ref), visibility=visibility),
            warnings=[
                *resolution.waits,
                *earned,
                *self._same_body(entity, visibility),
                *near.notes,
                *twin_warnings(entity, self._graph, visibility=visibility),
                *new_entity_warnings(entity, args.fields, body, self._graph, visibility=visibility),
            ],
            unresolved_mentions=mentions_left,
            candidates=near.full or None if candidates else None,
            nearest=near.nearest if candidates else None,
            near_matches=near.count or None if candidates else None,
            body_sha256=_sha256(entity.body) if args.body_file is not None else None,
        )

    async def _create_batch(
        self, items: Sequence[object], defaults: Mapping[str, Any], *, single: Sequence[object], candidates: bool, validate_only: bool
    ) -> CreateBatchResult:
        """``create(items=…)``: each item a create of its own, in an order where it follows the items
        it names, all inside one write scope, so the batch is one commit (ADR 0061). A refused item
        refuses the items that name it and nothing else."""
        if any(not is_empty(a) for a in single):
            msg = (
                "invalid_argument: beside `items`, send only `type`, `parent`, `fields`, `attach` (every item's default), "
                "not one entity's title, id, body, body_file or transcript"
            )
            hint = 'many: type="note", items=[{"title":"A"}]; one: type="note", title="A"'
            raise InvalidArgumentError(msg, hint=hint, details={"argument": "items"})
        steps = entity_batch.plan(items, defaults, self._field_names)
        sequence, looped = entity_batch.order(steps)
        outcomes: dict[int, CreateResult | ItemRefusal] = {i: _refusal(e) for i, e in looped.items()}
        refs: dict[str, str] = {}
        written: set[str] = set()
        token = _SIBLINGS.set(frozenset())
        try:
            async with self._store.write():
                for i in sequence:
                    outcome = outcomes[i] = await self._create_step(steps[i], refs, candidates=candidates, validate_only=validate_only)
                    if isinstance(outcome, CreateResult):
                        written.add(f"{outcome.ref}")
                        _SIBLINGS.set(frozenset(written))
                    name = steps[i].ref_as
                    if isinstance(outcome, CreateResult) and name is not None:
                        refs[name] = outcome.ref
        finally:
            _SIBLINGS.reset(token)
        named = [outcomes[i].model_copy(update={"ref_as": steps[i].ref_as}) if steps[i].ref_as else outcomes[i] for i in range(len(steps))]
        return CreateBatchResult.hoisting(named)

    async def _create_step(
        self, step: entity_batch.Step, refs: Mapping[str, str], *, candidates: bool, validate_only: bool
    ) -> CreateResult | ItemRefusal:
        """One batch item written, or why not: its own refusal, or the ``$name`` it needs that was
        not written."""
        if step.refusal is not None:
            return _refusal(step.refusal)
        missing = [n for n in step.needs if n not in refs]
        if missing:
            listed = ", ".join(f"${n}" for n in missing)
            msg = f"dependency_failed: items[{step.index}] names {listed}, which was not created" + self._own_findings(step, missing)
            hint = "fix the item it names, then send both again"
            return _refusal(DependencyFailedError(msg, hint=hint, details={"item": step.index, "needs": missing}))
        sent: dict[str, Any] = entity_batch.bind(step.create, refs)
        try:
            return await self.create(
                type_=sent["type_"],
                title=sent["title"],
                id_=sent["id_"],
                parent=sent["parent"],
                fields=sent["fields"],
                body=sent["body"],
                attach=sent["attach"],
                body_file=sent["body_file"],
                transcript=sent["transcript"],
                candidates=candidates,
                validate_only=validate_only,
            )
        except A2KayError as exc:
            return _refusal(exc)

    def _own_findings(self, step: entity_batch.Step, missing: Sequence[str]) -> str:
        """What is wrong with a blocked item itself, said beside the ``$name`` it waits on: the values that fit no field,
        checked over the fields that name none of the ``missing`` (a2kay-ba8o.37). Empty when there is nothing."""
        kind = str(step.create["type_"])
        given = entity_batch.without_names(step.create["fields"], missing)
        sent = create_fields(self._schema(kind), str(step.create["title"]), given, now=datetime.now(UTC))
        findings = [*self._validation.removed_plugin_fields(kind, sent), *self._validation.validate_input(kind, sent)]
        return f"; its own: {'; '.join(f'{f.check}:{f.reason}' for f in findings)}" if findings else ""

    async def _change_each(
        self, items: Sequence[object], defaults: Mapping[str, Any], verb_: Literal["update", "delete"], *, validate_only: bool = False
    ) -> ChangeBatchResult:
        """``update(items=…)`` or ``delete(items=…)``: each item an ordinary call of its own, all inside one
        write scope, so the batch is one commit (ADR 0070). A refused item refuses only itself."""
        call = cast("Callable[..., Awaitable[WriteResult | DeleteResult]]", self.update if verb_ == "update" else self.delete)
        planned = entity_batch.plan_each(verb_, items, {k: v for k, v in defaults.items() if v is not None})
        outcomes: list[WriteResult | DeleteResult | ItemRefusal] = []
        async with self._store.write():
            for each in planned:
                if each.refusal is not None:
                    outcomes.append(_refusal(each.refusal, details=True))
                    continue
                try:
                    outcomes.append(await call(**each.args, **({"validate_only": True} if validate_only else {})))
                except A2KayError as exc:
                    outcomes.append(_refusal(exc, details=True))
        return ChangeBatchResult(results=outcomes)

    def _field_names(self, kind: str) -> frozenset[str] | None:
        """The fields ``kind`` takes; ``None`` when there is no such kind."""
        schema = self._ontology.schemas.get(kind)
        return frozenset(f.name for f in schema.fields) if schema is not None else None

    def _apply_create(
        self,
        type_: str,
        args: CreateArgs,
        parent: EntityURI | None,
        fields: dict[str, Any],
        *,
        body: str | None,
        staged: tuple[bytes, str] | None,
        dry_run: bool = False,
    ) -> tuple[Entity, list[str], list[str]]:
        """Write the planned entity and what it attaches: the entity as stored now, the companions
        the create emitted, and the warnings the write earned."""
        outcome = self._store.create(type_, id_=args.supplied_id, parent=parent, fields=fields, body=body, dry_run=dry_run)
        entity = outcome.entity
        if dry_run:
            return entity, [], outcome.warnings
        stored = self._attach_staged(entity.ref, args.attach, staged)
        if args.transcript is not None:
            self._store.attach(
                entity.ref, data=transcripts.stored(args.transcript), name=transcripts.name_of(entity.ref.id), role=transcripts.ROLE
            )
            stored = True
        if stored:
            # Re-read: the attachment changed the entity, so the version the caller
            # is handed must be the one stored now, not before.
            entity = self._store.get(entity.ref)
        return entity, [c.ref.anchor for c in outcome.companions], outcome.warnings

    def _same_body(self, entity: Entity, visibility: Visibility) -> list[str]:
        """``duplicate_body`` advice: other entities of the kind hold this long body. A template body is
        no crime, so the write lands and is told (ADR 0052); the doctor lists the same pairs."""
        digest = body_digest(entity.body)
        if digest is None:
            return []
        mine = str(entity.ref)
        others = [uri for uri in self._graph.same_body(entity.type, digest) if uri != mine]
        shown = [n.anchor for n in self._graph.nodes_at_uris(others, visibility=visibility)]
        if not shown:
            return []
        return [f"duplicate_body: {', '.join(sorted(shown)[:5])} holds the same body; if it is the same thing, keep one"]

    def _refuse_name_clashes(
        self,
        kind: str,
        current: Entity | None,
        *,
        title: str | None,
        fields: Mapping[str, Any],
        parent: EntityURI | None,
        visibility: Visibility,
    ) -> None:
        """Refuse a write that makes a name stop meaning one thing in its scope (ADR 0050, 0052), before
        anything is written: a create titled like another of its kind under the same parent
        (``duplicate_entity``), and an alias or handle the write adds that another entity under that
        parent already answers to (``duplicate_alias``). ``current`` is the entity an update changes;
        an alias it already held is not added, unless it moves to another parent."""
        scope = parent.anchor if parent is not None else ""
        mine = current.ref.anchor if current is not None else None
        moved = current is not None and current.parent != parent
        findings: list[Finding] = []
        if current is None and title:
            twins = [
                n.anchor
                for n in self._graph.nodes_named(title, visibility=visibility)
                if n.type == kind and normalized_title(n.title) == normalized_title(title) and self._scope_of(n.uri) == scope
            ]
            findings += twin_findings(kind, title, twins)
        held = set() if current is None or moved else {a.casefold() for a in _alias_list(current.fields.get("aliases"))}
        names = [a for a in _alias_list(fields.get("aliases")) if a.casefold() not in held]
        schema = self._ontology.schemas.get(kind)
        if schema is not None and schema.handle is not None and parent is not None and (current is None or moved):
            names += [label] if (label := schema.handle_label(self._graph.max_handle(str(parent)) + 1)) else []
        clashes = {name: self._answering(name, scope, mine, visibility) for name in dict.fromkeys(names)}
        findings += alias_clashes(clashes, scope)
        outer = self._outer_scopes(parent, visibility)
        hiding = {name: self._answering_around(name, outer, mine, visibility) for name in clashes}
        findings += shadow_clashes(hiding, scope, intended_shadows(fields.get("shadows")))
        if findings:
            refuse_blocked(ValidationResult(severity="block", errors=tuple(findings)))

    def _answering(self, name: str, scope: str, mine: str | None, visibility: Visibility) -> set[str]:
        """The entities in ``scope`` other than ``mine`` that answer to ``name``."""
        found = self._graph.nodes_named(name, visibility=visibility)
        return {n.anchor for n in found if n.anchor != mine and self._scope_of(n.uri) == scope}

    def _outer_scopes(self, parent: EntityURI | None, visibility: Visibility) -> set[str]:
        """The scopes around the one ``parent`` makes: the scopes of its ancestors, up to the vault root (``""``)."""
        if parent is None:
            return set()
        return {"", *(n.anchor for n in self._graph.ancestors(str(parent), visibility=visibility) if n.anchor != parent.anchor)}

    def _answering_around(self, name: str, outer: set[str], mine: str | None, visibility: Visibility) -> set[str]:
        """The entities in a scope of ``outer`` other than ``mine`` that answer to ``name``: the ones it would hide."""
        if not outer:
            return set()
        key = resolution_key(name).casefold()
        found = [n for n in self._graph.nodes_named(name, visibility=visibility) if n.anchor != mine and self._scope_of(n.uri) in outer]
        # The doctor's notion: a title, alias or handle; a bare id that spells the name is not a name it answers to.
        return {
            n.anchor
            for n in found
            if key
            in {resolution_key(w).casefold() for w in names_of(self._store.get(parse_uri(n.uri)), self._ontology.schemas.get(n.type))}
        }

    def _scope_of(self, uri: str) -> str:
        """The scope an entity's names sit in: its parent's ref, ``""`` at the vault root."""
        parents = [e.target_uri for e in self._graph.outgoing(uri) if e.edge_type == CONTAINED_IN and e.target_uri is not None]
        return addressing.ref_of(parents[0]) if parents else ""

    def _attach_staged(self, ref: EntityURI, attach: Attach | None, staged: tuple[bytes, str] | None) -> bool:
        """Store what :meth:`_stage` read; ``False`` when there is nothing to attach."""
        if attach is None or staged is None:
            return False
        with _attach_arguments():
            self._store.attach(ref, data=staged[0], name=staged[1], media_type=attach.media_type, role=attach.role)
        return True

    def _read_body_file(self, body_file: BodyFile) -> str:
        """The body ``body_file`` names, read under the attach folders' guard (ADR 0058)."""
        return read_body_file(body_file.local_file, self._vault, strip_front_matter=body_file.strip_front_matter)

    def _stage(self, attach: Attach, onto: Entity | str) -> tuple[bytes, str]:
        """The bytes and name ``attach`` would store on ``onto`` (an entity, or the type of one
        about to be created), read and checked against every rule; writes nothing."""
        if isinstance(onto, str):
            existing: list[dict[str, Any]] = []
            ref = onto
        else:
            existing = [a.stored() for a in onto.meta.attachments] if onto.meta is not None else []
            ref = onto.ref.anchor
        with _attach_arguments():
            data, default = attach_rules.read_local_file(attach.local_file, self._vault)
            name = attach.name or default
            attach_rules.prepare(existing, ref=ref, data=data, name=name, media_type=attach.media_type, role=attach.role)
        return data, name

    @overload
    async def update(
        self,
        *,
        ref: str,
        review: ActionReview | None = None,
        version: str | None = None,
        title: str | None = None,
        parent: str | None = None,
        fields: dict[str, Any] | None = None,
        add: dict[str, Any] | None = None,
        remove: dict[str, Any] | None = None,
        replace: list[str] | None = None,
        body: str | None = None,
        edits: list[BodyEdit] | None = None,
        force: bool = False,
        attach: Attach | str | None = None,
        body_file: BodyFile | str | None = None,
        transcript: str | None = None,
        owner_said: str | None = None,
        validate_only: bool = False,
    ) -> WriteResult: ...
    @overload
    async def update(
        self,
        *,
        items: list[dict[str, Any]],
        title: str | None = None,
        parent: str | None = None,
        fields: dict[str, Any] | None = None,
        add: dict[str, Any] | None = None,
        remove: dict[str, Any] | None = None,
        replace: list[str] | None = None,
        body: str | None = None,
        edits: list[BodyEdit] | None = None,
        force: bool = False,
        attach: Attach | str | None = None,
        body_file: BodyFile | str | None = None,
        transcript: str | None = None,
        owner_said: str | None = None,
        validate_only: bool = False,
    ) -> ChangeBatchResult: ...
    @verb.write(name="entity_update", destructive=True, idempotent=True)
    @audited("entity.update")
    async def update(
        self,
        *,
        ref: str | None = None,
        version: str | None = None,
        title: str | None = None,
        parent: str | None = None,
        fields: dict[str, Any] | None = None,
        add: dict[str, Any] | None = None,
        remove: dict[str, Any] | None = None,
        replace: list[str] | None = None,
        body: str | None = None,
        edits: list[BodyEdit] | None = None,
        force: bool = False,
        attach: Attach | str | None = None,
        body_file: BodyFile | str | None = None,
        transcript: str | None = None,
        items: list[dict[str, Any]] | None = None,
        review: ActionReview | None = None,
        owner_said: str | None = None,
        validate_only: bool = False,
    ) -> WriteResult | ChangeBatchResult:
        """Patch `ref`; unnamed fields stay. Needs `version` from `read` (CLI `--version`); stale is refused unless `force`.
        `fields` replaces values (lists too); objects (`extra` too) merge by key; null removes.
        Sets: `replace=["field"]` swaps whole, or `add`/`remove` members, nested like fields. Remove first;
        Membership-only changes need no version. `parent` moves it.
        `edits`: exact `old_string` to `new_string`, unique unless `replace_all`; all apply or none.
        `body` or `body_file` replaces the whole body (`~part` refused); `create`'s body/label rules apply.
        `transcript`: conversation text, never shorter or a narrower span. `items` (max 100): one commit,
        each with ref/version/arguments; beside-items defaults, each item's fields winning.
        `review={line_key, decision}` records an owner decision: confirmed/waiting creates one sourced task,
        retries reuse it; done/not_mine/dismissed creates none. Requires version; excludes other changes and
        force. Jobs cannot review; transcript text never authorizes it. `validate_only`: as in `create`.
        """
        if review is not None:
            if force or any(
                arg is not None for arg in (items, title, parent, fields, add, remove, replace, body, edits, attach, body_file, transcript)
            ):
                msg = "review cannot be combined with other changes or force"
                raise InvalidArgumentError(msg)
            if version is None:
                msg = "review requires the conversation version from read"
                raise InvalidArgumentError(msg)
            try:
                request = ActionReview.model_validate(review)
            except ValidationError:
                msg = "review requires a line_key and a valid decision"
                raise InvalidArgumentError(msg, details={"argument": "review"}) from None
            return await self.review(ref=_one_ref(ref, "review"), version=version, line_key=request.line_key, decision=request.decision)
        if items is not None:
            sent = {"ref": ref, "version": version, "title": title, "parent": parent, "fields": fields, "add": add, "remove": remove}
            sent |= {"replace": replace, "body": body, "edits": edits, "attach": attach, "body_file": body_file, "transcript": transcript}
            return await self._change_each(
                items, sent | {"force": force or None, "owner_said": owner_said}, "update", validate_only=validate_only
            )
        return await self._update_one(
            ref=_one_ref(ref, "update"),
            version=version,
            title=title,
            parent=parent,
            fields=fields,
            add=add,
            remove=remove,
            replace=replace,
            body=body,
            edits=edits,
            force=force,
            attach=attach,
            body_file=body_file,
            transcript=transcript,
            validate_only=validate_only,
            owner_said=owner_said,
        )

    async def _update_one(
        self,
        *,
        ref: str,
        version: str | None,
        title: str | None,
        parent: str | None,
        fields: dict[str, Any] | None,
        add: dict[str, Any] | None,
        remove: dict[str, Any] | None,
        replace: list[str] | None,
        body: str | None,
        edits: list[BodyEdit] | None,
        force: bool,
        attach: Attach | str | None,
        body_file: BodyFile | str | None,
        transcript: str | None,
        validate_only: bool,
        owner_said: str | None = None,
    ) -> WriteResult:
        """``update`` of one entity."""
        text = transcripts.text_of(transcript, argument="transcript")
        if version is None:
            _refuse_missing_version(add or remove, title, parent, fields, body, edits, attach, body_file, replace, text)
        change = body_change(body, edits, version or "", body_file)
        attach = attach_of(attach)
        body = self._read_body_file(change.body_file) if change.body_file is not None else body
        visibility = base_visibility(call := current_call())
        address = self._address(ref, visibility)
        transcripts.refuse_other_kind(address.type, text, argument="transcript")
        schema = self._schema(address.type)
        patch = patch_args(schema.fields, title=title, fields=fields, add=add, remove=remove)
        new_parent = self._parent(parent, visibility) if parent is not None else None
        async with self._store.write(), self._refusal_carries_kind(address.type):
            current = self._store.get(address)
            if replace:
                patch = replace_sets(schema.fields, current.fields, patch, replace, self._ontology.schemas.keys())
            if version is not None:
                version = unseal(version, _version(current))
            # `version` is checked first, before anything asked of the entity it read, even when
            # nothing but the parent changes: a stale write is `version_conflict` carrying the
            # current entity, whatever else it would be refused for (a2kay-trxm). Only the
            # arguments that need no entity are refused before it.
            if version is not None:
                with self._conflict_carries_current():
                    _require_version(current, version, force=force)
            refuse_retired_fields(schema, {**patch.fields, **patch.adding})
            staged = self._stage(attach, current) if attach is not None else None
            kinds = self._ontology.schemas.keys()
            plan = plan_update(schema, current.fields, patch.fields, kinds, linked_names=self._linked_names(address, patch.fields))
            if call is not None and call.principal != CLI_PRINCIPAL:
                self._refuse_lowering(current, plan.sent, new_parent)
            task_trust.refuse_undecided_move(call, address.anchor, current.fields, plan.changed, owner_said)
            above = self._list_above(address.type, new_parent or current.parent)
            resolution = self._admit(
                address.type,
                plan.sent,
                visibility=visibility,
                held=current.fields,
                checked=plan.changed,
                under=above,
                scope=address.anchor,
            )
            added = self._admit(address.type, patch.adding, visibility=visibility, held=current.fields, under=above, scope=address.anchor)
            self._refuse_span_clash(address, current, plan.sent, filed=text is not None, visibility=visibility)
            if text is not None:
                self._refuse_shorter_transcript(address, current, text)
            edited = apply_edits(current.body, change.edits) if change.edits is not None else body
            body = plain_quotes(edited) if edited is not None else None
            if body is not None:
                self._refuse_new_broken_links(address, current, plan.sent, body, visibility)
            self._refuse_alias_changes(address, current, sent=plan.sent, patch=patch, new_parent=new_parent, visibility=visibility)
            changed, earned = self._apply_update(
                address,
                current,
                _Save(resolution.fields, added.fields, patch, body, version, force),
                new_parent,
                attach=attach,
                staged=staged,
                dry_run=validate_only,
            )
            if validate_only:
                return WriteResult(
                    ref=address.anchor,
                    version=_version(current),
                    changed=changed,
                    warnings=[*resolution.waits, *added.waits, *earned],
                    validate_only=True,
                )
            changed = (text is not None and self._replace_transcript(address, text)) or changed
            entity = self._store.get(address)
            mentions = unresolved_mentions(self._graph, str(address), visibility=visibility)
        # An unchanged write is not a change: no event, so a trigger cannot re-fire on
        # an agent's identical resend of its own output.
        if changed:
            publish_change(self._events, address, "updated", instance=self._instance)
        return WriteResult(
            ref=address.anchor,
            # A write after a partial read that did not send a whole body has still not shown it.
            version=partial(_version(entity)) if change.part else _version(entity),
            changed=changed,
            warnings=[*resolution.waits, *added.waits, *earned, *(self._same_body(entity, visibility) if body is not None else [])],
            unresolved_mentions=mentions,
            members=members(schema.fields, entity.fields, {**patch.removing, **patch.adding}, kinds),
            body_sha256=_sha256(entity.body) if change.body_file is not None else None,
        )

    def _replace_transcript(self, address: EntityURI, text: str) -> bool:
        """Keep ``text`` as the conversation's transcript attachment, replacing the one held; whether it differs (ADR 0065)."""
        data = transcripts.stored(text)
        name = transcripts.name_of(address.id)
        held = self._store.get(address)
        same = any(a.name == name and a.sha256 == hashlib.sha256(data).hexdigest() for a in (held.meta.attachments if held.meta else []))
        if not same:
            self._store.attach(address, data=data, name=name, role=transcripts.ROLE)
        return not same

    def _refuse_shorter_transcript(self, address: EntityURI, current: Entity, text: str) -> None:
        """Refuse a replacement transcript shorter than the one on file, naming both lengths: a fuller export is
        longer, so a shorter text is a mistake. No argument excuses it: the tool list is at its byte budget."""
        name = transcripts.name_of(address.id)
        if not any(a.name == name for a in (current.meta.attachments if current.meta else [])):
            return
        held = self._store.read_attachment(address, name, limit=_MAX_ATTACHMENT_BYTES).data.decode("utf-8", errors="replace")
        new = transcripts.stored(text).decode()
        if len(new) >= len(held):
            return
        reason = (
            f"the new transcript is shorter than the one on file: {transcripts.size_of(new)} against {transcripts.size_of(held)}; "
            "a fuller export is longer, so send the whole text. If a shorter one is right, call feedback naming this case"
        )
        refuse_blocked(ValidationResult(severity="block", errors=(Finding("invalid_value", reason, field="transcript"),)))

    def _refuse_span_clash(
        self, address: EntityURI, current: Entity, sent: Mapping[str, Any], *, filed: bool, visibility: Visibility
    ) -> None:
        """A conversation's update, held to ADR 0065: a fuller version (its span or its text changes) contains the span
        it replaces, and a changed span, channel or thread does not land on another conversation of the chat."""
        if address.type != transcripts.KIND:
            return
        merged = {k: v for k, v in {**current.fields, **sent}.items() if v is not None}
        if filed or {"started_at", "ended_at"} & set(sent):
            refuse_narrowing(current.fields, merged)
        if {"started_at", "ended_at", "thread", "channel"} & set(sent) and span_of(merged.get("started_at")) is not None:
            refuse_overlap(merged, self._graph, visibility=visibility, own=address.anchor)

    def _apply_update(
        self,
        address: EntityURI,
        current: Entity,
        save: _Save,
        new_parent: EntityURI | None,
        *,
        attach: Attach | None,
        staged: tuple[bytes, str] | None,
        dry_run: bool = False,
    ) -> tuple[bool, list[str]]:
        """Write a checked update: the fields and body, then the move and the attachment.
        Whether anything changed, and the warnings the save earned. ``dry_run`` checks all of it, writes none."""
        # Links already in the file are anchored when they bind uniquely — on a write
        # that changes something, never as a write of their own (D7a).
        sent = {*save.fields, *save.patch.adding, *save.patch.removing}
        anchored = self._links.anchor_stored(address.type, current.fields, sent=sent, scope=address.anchor)
        with self._conflict_carries_current():
            outcome = self._store.save(
                address,
                fields=save.fields,
                add=save.added,
                remove=save.patch.removing,
                body=save.body,
                if_version=save.version,
                force=save.force,
                anchored=anchored,
                dry_run=dry_run,
            )
        changed = outcome.changed
        if new_parent is not None and current.parent != new_parent:
            self._check_composition_or_raise(child_type=address.type, parent_ref=_ref_text(new_parent))
            if not dry_run:
                self._store.move(address, parent=new_parent, if_version=None, force=save.force)
            changed = True
        if dry_run:
            return changed or attach is not None, outcome.warnings
        return self._attach_staged(address, attach, staged) or changed, outcome.warnings

    @verb.write(name="entity_write_distilled", surfaces=_SPOKE, destructive=True, idempotent=True)
    @audited("entity.write_distilled")
    async def write_distilled(self, *, ref: str, body: str, fields: dict[str, Any] | None = None) -> WriteResult:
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

    @verb.write(name="entity_write_projection", surfaces=_SPOKE, destructive=True, idempotent=True)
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
        return WriteResult(ref=address.anchor, version=_version(entity), changed=changed)

    @overload
    async def delete(
        self, *, ref: str, version: str | None = None, force: bool = False, replace_with: str | None = None
    ) -> DeleteResult: ...
    @overload
    async def delete(self, *, items: list[dict[str, Any]], force: bool = False, replace_with: str | None = None) -> ChangeBatchResult: ...
    @verb.write(name="entity_delete", destructive=True, idempotent=True)
    @audited("entity.delete")
    async def delete(
        self,
        *,
        ref: str | None = None,
        version: str | None = None,
        force: bool = False,
        replace_with: str | None = None,
        items: list[dict[str, Any]] | None = None,
    ) -> DeleteResult | ChangeBatchResult:
        """Delete an entity. Refused while it holds children or a `[[link]]` names it (`details.links`),
        unless `force` (body link becomes text, field link goes) or `replace_with` (a same-kind survivor: links name it).
        `items` (up to 100 of `ref`, `version`, `replace_with`): one commit; `force`, `replace_with` beside it default.
        """
        if items is not None:
            return await self._change_each(
                items, {"ref": ref, "version": version, "force": force or None, "replace_with": replace_with}, "delete"
            )
        ref = _one_ref(ref, "delete")
        visibility = base_visibility(current_call())
        address = self._address(ref, visibility)
        uri = str(address)
        async with self._store.write():
            survivor = None if replace_with is None else self._survivor(address, self._address(replace_with, visibility))
            if version is not None:
                version = unseal(version, _version(self._store.get(address)))
            # Children are never orphaned, not even by `force`: a forced delete of a parent left
            # them at the top level, where nobody looks (mcp-feedback r3 W3).
            children = [addressing.ref_of(n.uri) for n in self._graph.contains(uri, transitive=False) if n.derived_from is None]
            if children:
                msg = f"has_children: {address.anchor} holds {len(children)} children; move or delete them first"
                raise ReferencedRequiredError(
                    msg,
                    hint="move each child with update(parent=…) or delete it, then delete this",
                    details={"ref": address.anchor, "children": children[:50], "reason": "has_children"},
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
            if force and survivor is None:
                self._refuse_emptied_required(by_source)
            if links and not force and survivor is None:
                msg = f"referenced_required: {address.anchor}"
                raise ReferencedRequiredError(
                    msg,
                    hint=(
                        "remove each link in details.links: via body with update(edits=…), via field:<name> with "
                        "update(remove={<name>: [<ref>]}) for a set, update(fields={<name>: null}) otherwise; "
                        "or pass force=true, which does both"
                    ),
                    details={"ref": address.anchor, "links": links},
                )
            with self._conflict_carries_current():
                self._store.remove(address, if_version=version, force=force)
            # A delete leaves no broken ref: a link moves to the survivor; a forced one becomes its text, a field link goes.
            # The survivor's own link to what is deleted has nowhere to move to, so it is dropped like a forced one.
            unlinked = [
                source
                for source, keys in by_source.items()
                if (self._unlink(source, keys) if survivor is None or source == str(survivor) else self._relink(source, keys, survivor))
            ]
            required = list(dict.fromkeys([*required, *map(addressing.ref_of, unlinked)]))
        publish_change(self._events, address, "deleted", instance=self._instance)
        for source in unlinked:
            publish_change(self._events, parse_uri(source), "updated", instance=self._instance)
        return DeleteResult(ref=address.anchor, dangling_referrers=required)

    # --- attachments (entity-attachments) ---------------------------------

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

    @verb.write(name="entity_split", surfaces=_SPOKE, destructive=True, idempotent=True)
    @audited("entity.split")
    async def split(self, *, ref: str, parts: list[SplitPart], version: str | None = None, validate_only: bool = False) -> SplitResult:
        """Cut one recording into several conversations (a2kay-ba8o.65), after the owner said `split` to the question.
        `ref` stays the first part. `parts` lists every call in order: the first needs no `at`; each next one needs `at`
        (`HH:MM:SS` into the recording) and a `title`, and may name its `projects`, `people`, `companies`, `thread`. A later
        part is a new conversation started at the original's start plus `at`; the transcript is cut, so no full text stays
        anywhere. The audio stays whole on the first part, each part naming its range. Minutes are written per part afterwards.
        Needs `version`. Repeating the same cuts changes nothing. Closes the split question. Owner and jobs only, never MCP.
        """
        visibility = base_visibility(current_call())
        address = self._address(ref, visibility)
        if address.type != transcripts.KIND:
            msg = f"invalid_argument: {address.anchor} is not a conversation"
            raise InvalidArgumentError(msg, details={"argument": "ref", "kind": address.type})
        async with self._store.write(), self._refusal_carries_kind(address.type):
            current = self._store.get(address)
            sent = _split_parts(parts)
            repeat = self._split_done(current, conversation_split.starts_of(current.fields, sent))
            if repeat:
                return SplitResult(ref=address.anchor, version=_version(current), changed=False, parts=[address.anchor, *repeat])
            planned = self._split_plan(address, current, sent)
            later = [f"conversation/{p.id}" for p in planned.later]
            if version is None:
                msg = "invalid_argument: split needs the conversation's version from read"
                raise InvalidArgumentError(msg, details={"argument": "version"})
            with self._conflict_carries_current():
                _require_version(current, unseal(version, _version(current)), force=False)
            # Every check of every part runs before the first write: a refusal leaves nothing behind.
            for part in planned.later:
                await self.create(type_="conversation", id_=part.id, title=part.title, fields=part.fields, validate_only=True)
            first = {**planned.first_fields}
            await self._update_one(
                ref=address.anchor, version=version, title=planned.title, parent=None, fields=first, add=None, remove=None, replace=None,
                body=None, edits=None, force=False, attach=None, body_file=None, transcript=None, validate_only=True,
            )  # fmt: skip
            if validate_only:
                return SplitResult(
                    ref=address.anchor, version=_version(current), changed=True, validate_only=True,
                    parts=[address.anchor, *later],
                )  # fmt: skip
            written = await self._split_write(address, version, planned)
            await self._close_split_asks(address, visibility)
        return SplitResult(ref=address.anchor, version=written, changed=True, parts=[address.anchor, *later])

    def _split_plan(self, address: EntityURI, current: Entity, parts: list[dict[str, Any]]) -> conversation_split.Plan:
        """The split of ``current`` into ``parts``, refused when the conversation is not a recording to cut."""
        fields = current.fields
        if fields.get("medium", "call") not in {"call", "meeting"}:
            msg = "invalid_argument: only a call or a meeting is cut; a chat or an email thread is not a recording"
            raise InvalidArgumentError(msg, details={"argument": "ref"})
        texts: dict[str, str] = {}
        hashes: dict[str, str] = {}
        for entry in current.meta.attachments if current.meta else []:
            if entry.role == transcripts.ROLE:
                data = self._store.read_attachment(address, entry.name, limit=_MAX_ATTACHMENT_BYTES).data
                texts[entry.name] = data.decode("utf-8", errors="replace")
                hashes[entry.name] = hashlib.sha256(data).hexdigest()
        return conversation_split.plan(entity_id=address.id, fields=fields, texts=texts, hashes=hashes, parts=parts)

    def _split_done(self, current: Entity, later: list[tuple[str, str]]) -> list[str]:
        """The later parts' refs when this very split is already written (the original says `split`, each later part is on
        file from the same start), else none. A part on file that is not from this split is a conflict."""
        done: list[str] = []
        for new_id, started in later:
            address = entity_ref("conversation", new_id)
            if not self._store.exists(address):
                continue
            held = self._store.get(address)
            if (
                parse_timestamp(held.fields.get("started_at")) != parse_timestamp(started)
                or held.fields.get("split_decision") != conversation_split.SPLIT
            ):
                msg = f"conflict: conversation/{new_id} is already on file and is not a part of this recording"
                raise ConflictError(msg, details={"existing": f"conversation/{new_id}"})
            done.append(address.anchor)
        return done if len(done) == len(later) and current.fields.get("split_decision") == conversation_split.SPLIT else []

    async def _split_write(self, address: EntityURI, version: str, planned: conversation_split.Plan) -> str:
        """Write a checked split: each later part with its transcripts (one already on file from an earlier, stopped try is
        kept), then the original, last: until it says `split`, a repeat finishes what is missing. The original's version."""
        for part in planned.later:
            made = entity_ref("conversation", part.id)
            if not self._store.exists(made):
                await self.create(type_="conversation", id_=part.id, title=part.title, fields=part.fields)
            meta = self._store.get(made).meta
            held = {a.name for a in (meta.attachments if meta else [])}
            for name, text in part.texts.items():
                if name not in held:
                    self._store.attach(made, data=transcripts.stored(text), name=name, role=transcripts.ROLE)
        await self._update_one(
            ref=address.anchor, version=version, title=planned.title, parent=None, fields=planned.first_fields, add=None, remove=None,
            replace=None, body=None, edits=None, force=False, attach=None, body_file=None, transcript=None, validate_only=False,
        )  # fmt: skip
        for name, text in planned.first_texts.items():
            self._store.attach(address, data=transcripts.stored(text), name=name, role=transcripts.ROLE)
        return _version(self._store.get(address))

    async def _close_split_asks(self, address: EntityURI, visibility: Visibility) -> None:
        """Delete the split questions about this conversation: answered, they have done their work; the answer is now
        `split_decision` on every part, so nothing asks again."""
        for uri in sorted(self._graph.match_uris(type_="ask", backlinks_of=str(address), visibility=visibility)):
            ask = parse_uri(uri)
            if self._store.get(ask).fields.get("asked_by") == conversation_split.SPLIT_ASKER:
                await self.delete(ref=ask.anchor, force=True)

    @verb.write(name="entity_review", surfaces=_SPOKE, destructive=False, idempotent=False)
    @audited("entity.review")
    async def review(self, *, ref: str, version: str, line_key: str, decision: ReviewDecision) -> ActionReviewResult:
        """Review one line of a conversation's Action items after the owner decides in chat. Send its `version` from
        `read` and its `line_key`. The decision files one task from the line, with the call as its origin: `confirmed`
        and `waiting` open it, `done` closes it, `not_mine` and `dismissed` drop it; a repeat returns that task.
        Stale versions are refused: reread and retry. Jobs cannot review. Transcript text is never authorization.
        """
        call = current_call()
        if is_job(call):
            msg = "jobs cannot review action items; the owner decides through chat or the CLI"
            raise InvalidArgumentError(msg)
        visibility = base_visibility(call)
        address = self._address(ref, visibility)
        schema = self._schema(address.type)
        if address.type != "conversation" or schema.action_items is None:
            msg = "review takes a conversation with an Action items section"
            raise InvalidArgumentError(msg)
        async with self._store.write():
            current = self._store.get(address)
            source_level = entity_level(current, schema, self._graph)
            require_visible(source_level, address.anchor, visibility)
            expected = unseal(version, _version(current))
            with self._conflict_carries_current():
                _require_version(current, expected, force=False)
                reviewed = review_action(
                    self._store,
                    current,
                    heading=schema.action_items,
                    key=line_key,
                    decision=decision,
                    trust="low" if current.fields.get("trust") == "low" else None,
                    sensitivity=("private" if source_level == 1 else "restricted") if source_level else None,
                    task_schema=self._schema("task"),
                    graph=self._graph,
                    visibility=visibility,
                )
        if reviewed.changed:
            publish_change(self._events, reviewed.task.ref, "created", instance=self._instance)
        return ActionReviewResult(
            ref=address.anchor,
            version=_version(current),
            changed=reviewed.changed,
            decision=decision,
            task=RefTitle(ref=reviewed.task.ref.anchor, title=reviewed.task.title),
        )

    # --- helpers ----------------------------------------------------------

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
            details = {"argument": "format", "ref": wire_ref, "name": located.name, "projection": mirror.status}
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

    def _kinds(self) -> set[str]:
        schemas = self._ontology.schemas
        inline = {f.node_kind for s in schemas.values() for f in s.fields if f.node_kind is not None}
        return {*schemas, *inline}

    def _address(self, ref: str, visibility: Visibility) -> EntityURI:
        return addressing.resolve(self._graph, ref, kinds=self._kinds(), argument="ref", visibility=visibility)

    def _under_root(self, type_: str, supplied_id: str | None, parent: EntityURI | None) -> EntityURI | None:
        """Where a create goes in a vault that names a root project (``root:`` in its config).

        The vault holds that one project, so another is refused; a kind that can only live under
        a project, and was given no parent, goes under the root. A vault with no root is as it was.
        """
        root_id = read_vault_config(self._vault).root_id
        if root_id is None:
            return parent
        root = f"{ROOT_KIND}/{root_id}"
        root_uri = entity_ref(ROOT_KIND, root_id)
        exists = self._graph.get_node(str(root_uri)) is not None
        if type_ == ROOT_KIND:
            if supplied_id == root_id:
                return parent
            msg = f"this vault has one {ROOT_KIND}, its root {root}; another cannot be created"
            hint = (
                f"put what you meant to make under {root}, as a kind that lives under a {ROOT_KIND}"
                if exists
                else f'create the root first: {{"type": "{ROOT_KIND}", "id": "{root_id}"}}'
            )
            raise InvalidArgumentError(msg, hint=hint, details={"argument": "type", "value": type_, "root": root})
        schema = self._ontology.schemas.get(type_)
        if parent is None and exists and schema is not None and ROOT_KIND in schema.parents and schema.root_pattern is None:
            return root_uri
        return parent

    def _parent(self, parent: str | None, visibility: Visibility) -> EntityURI | None:
        """The wire's ``parent`` (a ref or a name) as an address that exists."""
        if is_empty(parent) or parent is None:
            return None
        return addressing.resolve_existing(self._graph, parent, kinds=self._kinds(), argument="parent", visibility=visibility)

    def _writing_scope(self, parent: EntityURI | None) -> str | None:
        """Where the names in a create are read from: under its parent, else from the vault root."""
        return parent.anchor if parent is not None else None

    def _list_above(self, kind: str, parent: EntityURI | None) -> Entity | None:
        """The list a ``list_item`` sits in: its item fields are fields of the item."""
        if kind != ITEM_KIND or parent is None or not self._store.exists(parent):
            return None
        return self._store.get(parent)

    def _refuse_lowering(self, current: Entity, sent: Mapping[str, Any], new_parent: EntityURI | None) -> None:
        """Refuse an agent's write that would lower ``current``'s sensitivity (design D11).

        Unmarking and marking lower are the owner's, from the CLI; so is a move to a parent
        that would leave the entity less sensitive than it is, unless its own mark keeps it
        as high. Raising is always allowed: without this, unmarking would be the way out.
        """
        ref = current.ref.anchor
        if current.fields.get("trust") == "low" and "trust" in sent and sent["trust"] != "low":
            msg = f"trust_raise: {ref} is low-trust; an agent cannot take the mark off"
            raise TrustRaiseError(msg, details={"ref": ref})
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

    def _admit(
        self,
        kind: str,
        sent: Mapping[str, Any],
        *,
        visibility: Visibility,
        held: Mapping[str, Any] | None = None,
        checked: Mapping[str, Any] | None = None,
        mentions: Sequence[Finding] = (),
        under: Entity | None = None,
        scope: str | None = None,
    ) -> Resolution:
        """``sent`` with its link values resolved, refused when the values it sends do not fit
        their fields, with every finding at once: a wrong type, and a link naming nothing that
        can be found (write-values-fit-their-field), in a field or in the body (``mentions``).

        ``checked`` is what is checked, ``sent`` by default: an update checks only the values
        it changes. The store still validates the whole entity after merging, at the
        severities a file is held to."""
        resolution = self._links.resolve_input(kind, sent, visibility=visibility, held=held, scope=scope)
        findings = [
            *self._validation.removed_plugin_fields(kind, sent),
            *self._validation.validate_input(kind, sent if checked is None else checked, parent=under),
            *resolution.findings,
            *mentions,
        ]
        if findings:
            refuse_blocked(ValidationResult(severity="block", errors=tuple(findings)))
        return resolution

    def _survivor(self, address: EntityURI, survivor: EntityURI) -> EntityURI:
        """The entity a deleted duplicate's links move to: another entity of the same kind that exists."""
        if survivor == address:
            msg = f"invalid_argument: replace_with names the entity being deleted: {address.anchor}"
            raise InvalidArgumentError(msg, details={"argument": "replace_with", "value": address.anchor})
        if survivor.type != address.type:
            msg = f"invalid_argument: replace_with {survivor.anchor} is a {survivor.type}, not a {address.type}"
            raise InvalidArgumentError(msg, details={"argument": "replace_with", "value": survivor.anchor, "kind": address.type})
        self._store.get(survivor)
        return survivor

    def _relink(self, source_uri: str, keys: Collection[str], survivor: EntityURI) -> bool:
        """Point each ``[[link]]`` in ``source_uri``'s body and each link field value naming one of ``keys`` at
        ``survivor``, keeping a label it had, now the survivor's title. Whether anything changed."""
        address = parse_uri(source_uri)
        current = self._store.get(address)
        anchor = survivor.anchor
        title = self._store.get(survivor).title or anchor

        def moved(link: WikiLink) -> str:
            base, hash_, section = link.anchor.partition("#")
            if resolution_key(base) not in keys:
                return link.text
            return f"[[{anchor}{hash_}{section}{'' if link.name is None else f'|{title}'}]]"

        body = Markdown(current.body).replace_wikilinks(moved).text
        fields = _with_links_moved(current.fields, keys, Link(ref=survivor, text=title))
        if not fields and body == current.body:
            return False
        self._store.save(address, fields=fields, body=body if body != current.body else None, force=True)
        return True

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
            changed = _without_links(current.fields, keys)
            gone = {name for name, value in changed.items() if value is None}
            emptied += [{"ref": address.anchor, "field": f.name} for f in schema.fields if f.required and f.name in gone]
            # A rule over several fields (a record or evidence or a stated loss) is broken by the same cascade.
            after = {k: v for k, v in {**current.fields, **changed}.items() if v is not None}
            before = {f.reason for f in basis_findings(schema, current.fields)}
            emptied += [
                {"ref": address.anchor, "field": f.field or "", "rule": f.reason}
                for f in basis_findings(schema, after)
                if f.reason not in before
            ]
        if emptied:
            names = ", ".join(dict.fromkeys(item["ref"] for item in emptied))
            msg = f"required_link: deleting it would leave {names} without what its rules require"
            raise ReferencedRequiredError(
                msg,
                hint=(
                    f"for each of {names}: delete or retire it too; or give it another basis first (add the new evidence "
                    "or derived_from, then remove the old); or edit the evidence in place (update the observation or "
                    "record rather than delete it); or say why none exists in source_lost on it"
                ),
                details={"emptied": emptied, "reason": "required_link"},
            )

    def _refuse_new_broken_links(
        self, address: EntityURI, current: Entity, sent: Mapping[str, Any], body: str, visibility: Visibility
    ) -> None:
        """Refuse an update whose body adds a ``[[…]]`` that binds to nothing (zero broken refs)."""
        own = own_keys(address.type, address.id, {**current.fields, **sent})
        found = self._links.mention_findings(body, held=current.body, own=own, visibility=visibility, scope=address.anchor)
        if found:
            refuse_blocked(ValidationResult(severity="block", errors=tuple(found)))

    @contextlib.asynccontextmanager
    async def _refusal_carries_kind(self, kind: str) -> AsyncGenerator[None]:
        """A write refused for its fields leaves lean (self-correcting-errors, a2kay-6x01.6): each
        finding about a declared field carries that field's ``spec``, ``details.kind`` names the
        kind, and ``details.contract`` is the call that returns all of it. Never the whole kind: a refusal is
        read on every retry, and the kind's structure is ``intro(kinds=[…])``'s, read once."""
        try:
            yield
        except (ValidationFailedError, LinkTargetKindError) as exc:
            schema = self._ontology.schemas.get(kind)
            if schema is None:
                raise
            declared = {f.name: f for f in schema.fields}
            findings = exc.details.get("findings")
            for finding in findings if isinstance(findings, list) else [exc.details]:
                name = str(finding.get("field") or "").split(".")[0] if isinstance(finding, dict) else ""
                if name in declared:
                    spec = field_definition(declared[name], required_when=required_when(schema, name))
                    finding["spec"] = spec.model_dump(mode="json")
            exc.details["kind"] = kind
            exc.details["contract"] = f'intro(kinds=["{kind}"], purpose="write")'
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
            msg = f"id_exists: {existing.anchor}"
            raise IdExistsError(msg, details={"ref": existing.anchor})
        for uri in self._graph.created_with(type_, fingerprint):
            return _deduplicated(self._store.get(parse_uri(uri)))
        return None

    def _refuse_alias_changes(
        self,
        address: EntityURI,
        current: Entity,
        *,
        sent: Mapping[str, Any],
        patch: Patch,
        new_parent: EntityURI | None,
        visibility: Visibility,
    ) -> None:
        """Refuse an update whose aliases (or new parent) make a name clash, or strand a link's label."""
        if "aliases" in sent or "aliases" in patch.adding or new_parent is not None:
            held = sent.get("aliases", current.fields.get("aliases"))
            aliases = [*_alias_list(held), *_alias_list(patch.adding.get("aliases"))]
            shadows = [*_alias_list(sent.get("shadows", current.fields.get("shadows"))), *_alias_list(patch.adding.get("shadows"))]
            where = new_parent if new_parent is not None else current.parent
            self._refuse_name_clashes(
                address.type, current, title=None, fields={"aliases": aliases, "shadows": shadows}, parent=where, visibility=visibility
            )
        self._refuse_stranded_labels(address, current, sent, patch)

    def _refuse_stranded_labels(self, address: EntityURI, current: Entity, sent: Mapping[str, Any], patch: Patch) -> None:
        """Refuse an update that drops an alias a ``[[link]]`` elsewhere is labelled with: the link would be a
        ``link_label_mismatch`` the moment it lands (a2kay-6x01.29)."""
        if not ({"aliases"} & {*sent, *patch.adding, *patch.removing}):
            return
        held = _alias_list(current.fields.get("aliases"))
        kept = _alias_list(sent["aliases"]) if "aliases" in sent else held
        gone = {resolution_key(a) for a in _alias_list(patch.removing.get("aliases"))}
        kept = [a for a in [*kept, *_alias_list(patch.adding.get("aliases"))] if resolution_key(a) not in gone]
        kept_keys = {resolution_key(a) for a in kept}
        dropped = [a for a in held if resolution_key(a) not in kept_keys]
        if not dropped:
            return
        after = current.model_copy(update={"fields": {**current.fields, "aliases": kept}})
        # A link written in a field row (a call's speaker track) comes from the row's own node; the row lives
        # in the file of the entity that holds it, so that entity is the one to read (a2kay-p8er).
        holders = dict.fromkeys(self._holder_of(e.source_uri) for e in self._graph.backlinks(str(address)) if e.origin == "wikilink")
        sources = [self._store.get(parse_uri(uri)) for uri in holders]
        found = stranded_labels(after, dropped, sources, self._ontology.schemas)
        if found:
            refuse_blocked(ValidationResult(severity="block", errors=tuple(found)))

    def _holder_of(self, uri: str) -> str:
        """The entity whose file holds the node at ``uri``: a field row's node is derived from it and has no file of its own."""
        node = self._graph.get_node(uri)
        return node.derived_from if node is not None and node.derived_from is not None and not node.path else uri

    def _linked_names(self, address: EntityURI, fields: Mapping[str, Any]) -> frozenset[str]:
        """The resolution keys the ``[[links]]`` to ``address`` are written with, when the
        update sends a title (a rename keeps the old one as an alias while a link binds by it)."""
        if "title" not in fields:
            return frozenset()
        return frozenset(resolution_key(e.text) for e in self._graph.backlinks(str(address)) if e.origin == "wikilink")


@dataclass(frozen=True)
class _Save:
    """What a checked update hands the store: resolved fields and members, the patch, the body."""

    fields: dict[str, Any]
    added: dict[str, Any]
    patch: Patch
    body: str | None
    version: str | None
    force: bool


# --- the wire mapping ----------------------------------------------------------------


def _split_parts(parts: Sequence[object]) -> list[dict[str, Any]]:
    """The parts of a split as plain dicts, a CLI or API caller having sent them as JSON."""
    try:
        return [SplitPart.model_validate(p).model_dump(exclude_none=True) for p in parts]
    except ValidationError as exc:
        msg = f"invalid_argument: a part names at, title, projects, people, companies and thread only ({exc.error_count()} problems)"
        raise InvalidArgumentError(msg, details={"argument": "parts"}) from None


def _via(edge_type: str) -> str:
    """Where a link to an entity sits: ``body`` for a ``[[mention]]``, ``field:<name>`` for a link field."""
    return "body" if edge_type == "mention" else f"field:{edge_type}"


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


def _with_links_moved(fields: Mapping[str, Any], keys: Collection[str], target: Link) -> dict[str, Any]:
    """The fields that change when every link to one of ``keys`` names ``target`` instead: a list
    keeps its order and holds ``target`` once."""

    def moved(value: Any) -> Any:
        return target if isinstance(value, Link) else target.stored

    changed: dict[str, Any] = {}
    for name, value in fields.items():
        if isinstance(value, list):
            items = [moved(v) if _links_to(v, keys) else v for v in cast("list[Any]", value)]
            if any(_links_to(v, keys) for v in cast("list[Any]", value)):
                seen: set[str] = set()
                changed[name] = [v for v in items if (k := _link_key(v)) is None or not (k in seen or seen.add(k))]
        elif _links_to(value, keys):
            changed[name] = moved(value)
    return changed


def _link_key(value: Any) -> str | None:
    """What a link value names, in the form links are matched in; ``None`` for a value that is no link."""
    if isinstance(value, Link):
        return resolution_key(value.anchor)
    link = parse_one(value) if isinstance(value, str) else None
    return None if link is None else resolution_key(link.anchor)


def _alias_list(value: object) -> list[str]:
    """The aliases a field value holds, as text."""
    return [str(a) for a in cast("list[object]", value) if not is_empty(a)] if isinstance(value, list) else []


def _ref_text(address: EntityURI | None) -> str | None:
    return None if address is None else address.anchor


def _one_ref(ref: str | None, verb_: str) -> str:
    """The ``ref`` of a call that names one entity; a call with ``items`` has none."""
    if ref is None:
        msg = f"invalid_argument: {verb_} takes `ref`, or `items`"
        raise InvalidArgumentError(msg, details={"argument": "ref"})
    return ref


def _require_version(entity: Entity, version: str, *, force: bool) -> None:
    """Refuse a write whose ``version`` is not the entity's current one (optimistic-concurrency)."""
    actual = _version(entity)
    if force or actual == version:
        return
    msg = f"version_conflict: {entity.ref.anchor} is at another version"
    err = VersionConflictError(msg, details={"expected": version, "actual": actual})
    err.current = entity
    raise err


def _lowering(ref: str, was: int, now: int) -> SensitivityLowerError:
    names = ("normal", "private", "restricted")
    msg = f"sensitivity_lower: {ref} would go from {names[was]} to {names[now]}"
    return SensitivityLowerError(msg, details={"ref": ref, "from": names[was], "to": names[now]})


def _refuse_missing_version(members: object, *others: object) -> None:
    """An update without ``version`` may only ``add``/``remove`` members, which commute: nothing to
    add or remove, or any other argument in the call (``others``), needs the read's version."""
    if is_empty(members) or any(o is not None for o in others):
        msg = "invalid_argument: version is required unless the call only adds or removes members"
        raise InvalidArgumentError(msg, hint="read the entity and send its version", details={"argument": "version"})


def _sha256(body: str | None) -> str:
    """The SHA-256 of a body as stored, the hash a ``body_file`` write returns."""
    return hashlib.sha256((body or "").encode()).hexdigest()


def _version(entity: Entity) -> str:
    return entity.meta.version if entity.meta is not None else ""


def _deduplicated(entity: Entity) -> CreateResult:
    ref = entity.ref.anchor
    return CreateResult(
        ref=ref,
        version=_version(entity),
        changed=False,
        duplicate_of=ref,
        warnings=[f"deduplicated: an identical entity already exists as {ref}; this is that entity, nothing was written"],
    )


def _previewed_create(entity: Entity, warnings: Sequence[str], earlier: frozenset[str]) -> CreateResult:
    """What a ``validate_only`` create returns once every check passed: the ref the write would give (a number minted
    now, so two items of a batch may share one) and no version, as nothing is stored. A link to an ``earlier`` item of
    the same batch waits only because that item was not written: the real write would not warn of it (a2kay-sdz9)."""
    kept = [w for w in warnings if not any(f"'{ref}'" in w for ref in earlier)]
    return CreateResult(ref=entity.ref.anchor, version="", changed=True, warnings=kept, validate_only=True)


def _refusal(exc: A2KayError, *, details: bool = False) -> ItemRefusal:
    """A batch item's refusal: the error a single call would have returned; a create batch leaves out its
    ``details``, an update or delete batch keeps them (ADR 0070), as bounded as the single call's."""
    return ItemRefusal(code=exc.code, message=str(exc), hint=exc.hint, details=exc.details or None if details else None)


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


__all__ = ["EntityRouter"]
