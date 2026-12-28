"""The create verb of :class:`~a2kay.routers.entity.EntityRouter`: one create, a batch of them, and the plan each writes."""

from __future__ import annotations

import hashlib
from contextvars import ContextVar
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Annotated, Literal, cast, overload

from lean_wire import is_empty
from pydantic import Field

from a2kay.core.calls import transcript as transcripts
from a2kay.core.calls.call_context import base_visibility, current_call
from a2kay.core.events import publish_change
from a2kay.core.typed_errors import (
    A2KayError,
    DependencyFailedError,
    IdExistsError,
    InvalidArgumentError,
)
from a2kay.core.uri import parse as parse_uri
from a2kay.core.uri import ref as entity_ref
from a2kay.core.vault.fingerprint import create_fingerprint
from a2kay.core.writes.write_plan import create_fields, own_keys
from a2kay.routers import _base as verb
from a2kay.routers import entity_batch
from a2kay.routers.entity_args import CreateArgs, create_args, split_title
from a2kay.routers.entity_policy import EntityPolicy
from a2kay.routers.entity_support import (
    attach_arguments,
    deduplicated,
    forward,
    previewed_create,
    ref_text,
    refusal,
    sha256_of,
    version_of,
)
from a2kay.services import task_trust
from a2kay.services.audit.middleware import audited
from a2kay.services.content_checks import (
    body_digest,
    plain_quotes,
)
from a2kay.services.conversation_twins import refuse_overlap, require_time, twin_warnings
from a2kay.services.entity.view import made_links
from a2kay.services.links.resolution import UnresolvedMention, unresolved_mentions
from a2kay.services.new_entity_hints import new_entity_warnings
from a2kay.services.retired_fields import refuse_retired_fields
from a2kay.services.search.novelty import NearMatches
from a2kay.services.search.novelty import candidates as near_matches
from a2kay.vaultfiles import attachments as attach_rules
from a2kay.vaultfiles.body_file import read_body_file
from a2kay.wire.models import (
    Attach,
    BodyFile,
    ChangeBatchResult,
    CreateBatchResult,
    CreateResult,
    DeleteResult,
    ItemRefusal,
    WriteResult,
)

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable, Mapping, Sequence

    from a2kay.core.entity import Entity
    from a2kay.core.sensitivity import Visibility
    from a2kay.core.uri import EntityURI

#: The refs the batch call in flight has written so far: its siblings, never near matches of one another (a2kay-ba8o.15).
_SIBLINGS: ContextVar[frozenset[str]] = ContextVar("a2kay_batch_siblings", default=frozenset())


class EntityCreates(EntityPolicy):
    """Create entities, one or many, and stage what they attach."""

    @overload
    async def create(
        self,
        *,
        type_: str,
        title: str | None = None,
        id_: str | None = None,
        parent: str | None = None,
        fields: dict[str, object] | None = None,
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
        items: list[dict[str, object]],
        type_: str | None = None,
        parent: str | None = None,
        fields: dict[str, object] | None = None,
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
        fields: dict[str, object] | None = None,
        body: str | None = None,
        attach: Attach | str | None = None,
        body_file: BodyFile | str | None = None,
        transcript: str | None = None,
        items: list[dict[str, object]] | None = None,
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
        sent = self._create_sent(type_, title, args)
        # A parent that an earlier item of this validated batch would create does not exist yet: nothing to check it against.
        unwritten = validate_only and parent in _SIBLINGS.get()
        parent_ref = self._under_root(type_, args.supplied_id, None if unwritten else self._parent(parent, visibility))
        scope = self._writing_scope(parent_ref)
        # Read and checked before anything is written: a refused attach used to leave the
        # entity behind, and every retry another (attach-allowlist r6).
        staged = self._stage(args.attach, type_) if args.attach is not None else None
        async with self._store.write(), self._refusal_carries_kind(type_):
            self._check_composition_or_raise(child_type=type_, parent_ref=ref_text(parent_ref))
            own = own_keys(type_, args.supplied_id, sent)
            mentions = self._links.mention_findings(body or "", held="", own=own, visibility=visibility, scope=scope)
            resolution = self._admit(
                type_, sent, visibility=visibility, mentions=mentions, under=self._list_above(type_, parent_ref), scope=scope
            )
            fingerprint = self._fingerprint(
                type_, parent=ref_text(parent_ref), fields=resolution.fields, body=body, args=args, staged=staged
            )
            first = self._first_create(type_, fingerprint, args.supplied_id)
            if first is not None:
                first = first.model_copy(update={"validate_only": True}) if validate_only else first
                return first.model_copy(update={"body_sha256": sha256_of(body)}) if args.body_file is not None else first
            if type_ == transcripts.KIND:
                refuse_overlap(resolution.fields, self._graph, visibility=visibility)
            self._refuse_name_clashes(type_, None, title=title, fields=resolution.fields, parent=parent_ref, visibility=visibility)
            entity, emitted, earned = self._apply_create(
                type_, args, parent_ref, resolution.fields, body=body, staged=staged, dry_run=validate_only
            )
            if validate_only:
                return previewed_create(entity, [*resolution.waits, *earned], _SIBLINGS.get())
            mentions_left = unresolved_mentions(self._graph, str(entity.ref), visibility=visibility)
            # After the write, never instead of it: the server does not merge (ADR 0055).
            near = near_matches(entity, self._schema(type_), self._graph, self._retrieval, visibility=visibility, skip=_SIBLINGS.get())
        publish_change(self._events, entity.ref, "created", instance=self._instance)
        return self._created(
            entity,
            args=args,
            body=body,
            emitted=emitted,
            mentions_left=mentions_left,
            near=near,
            waits=[*resolution.waits, *earned],
            visibility=visibility,
            candidates=candidates,
        )

    def _create_sent(self, type_: str, title: str, args: CreateArgs) -> dict[str, object]:
        """The fields a create sends: the kind's own, the title, and what a job's trust or a conversation's time adds."""
        sent = task_trust.filed_by_job(
            current_call(), type_, create_fields(self._schema(type_), title, args.fields, now=datetime.now(UTC)), args.fields
        )
        if type_ == transcripts.KIND:
            sent = require_time(sent, supplied_id=args.supplied_id)
        return sent

    @staticmethod
    def _fingerprint(
        type_: str,
        *,
        parent: str | None,
        fields: Mapping[str, object],
        body: str | None,
        args: CreateArgs,
        staged: tuple[bytes, str] | None,
    ) -> str:
        """The create's dedupe fingerprint: kind, parent, fields, body, and the hashes of what it attaches."""
        attach_sha = [hashlib.sha256(staged[0]).hexdigest()] if staged is not None else []
        if args.transcript is not None:
            attach_sha.append(hashlib.sha256(args.transcript.encode()).hexdigest())
        return create_fingerprint(type_, parent, fields, body, attach_sha)

    def _created(
        self,
        entity: Entity,
        *,
        args: CreateArgs,
        body: str | None,
        emitted: list[str],
        mentions_left: list[UnresolvedMention],
        near: NearMatches,
        waits: Sequence[str],
        visibility: Visibility,
        candidates: bool,
    ) -> CreateResult:
        """What a written create returns: its ref and version, what it linked, and every warning the write earned."""
        return CreateResult(
            ref=entity.ref.anchor,
            version=version_of(entity),
            changed=True,
            emitted=emitted,
            links=made_links(self._graph, str(entity.ref), visibility=visibility),
            warnings=[
                *waits,
                *self._same_body(entity, visibility),
                *near.notes,
                *twin_warnings(entity, self._graph, visibility=visibility),
                *new_entity_warnings(entity, args.fields, body, self._graph, visibility=visibility),
            ],
            unresolved_mentions=mentions_left,
            candidates=near.full or None if candidates else None,
            nearest=near.nearest if candidates else None,
            near_matches=near.count or None if candidates else None,
            body_sha256=sha256_of(entity.body) if args.body_file is not None else None,
        )

    async def _create_batch(
        self, items: Sequence[object], defaults: Mapping[str, object], *, single: Sequence[object], candidates: bool, validate_only: bool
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
        outcomes: dict[int, CreateResult | ItemRefusal] = {i: refusal(e) for i, e in looped.items()}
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
            return refusal(step.refusal)
        missing = [n for n in step.needs if n not in refs]
        if missing:
            listed = ", ".join(f"${n}" for n in missing)
            msg = f"dependency_failed: items[{step.index}] names {listed}, which was not created" + self._own_findings(step, missing)
            hint = "fix the item it names, then send both again"
            return refusal(DependencyFailedError(msg, hint=hint, details={"item": step.index, "needs": missing}))
        sent: dict[str, object] = entity_batch.bind(step.create, refs)
        try:
            return cast("CreateResult", await forward(self.create, sent, candidates=candidates, validate_only=validate_only))
        except A2KayError as exc:
            return refusal(exc)

    def _own_findings(self, step: entity_batch.Step, missing: Sequence[str]) -> str:
        """What is wrong with a blocked item itself, said beside the ``$name`` it waits on: the values that fit no field,
        checked over the fields that name none of the ``missing`` (a2kay-ba8o.37). Empty when there is nothing."""
        kind = str(step.create["type_"])
        fields = step.create["fields"]
        given = entity_batch.without_names(fields if isinstance(fields, dict) else {}, missing)
        sent = create_fields(self._schema(kind), str(step.create["title"]), given, now=datetime.now(UTC))
        findings = [*self._validation.removed_plugin_fields(kind, sent), *self._validation.validate_input(kind, sent)]
        return f"; its own: {'; '.join(f'{f.check}:{f.reason}' for f in findings)}" if findings else ""

    def _field_names(self, kind: str) -> frozenset[str] | None:
        """The fields ``kind`` takes; ``None`` when there is no such kind."""
        schema = self._ontology.schemas.get(kind)
        return frozenset(f.name for f in schema.fields) if schema is not None else None

    def _apply_create(
        self,
        type_: str,
        args: CreateArgs,
        parent: EntityURI | None,
        fields: dict[str, object],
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

    def _attach_staged(self, ref: EntityURI, attach: Attach | None, staged: tuple[bytes, str] | None) -> bool:
        """Store what :meth:`_stage` read; ``False`` when there is nothing to attach."""
        if attach is None or staged is None:
            return False
        with attach_arguments():
            self._store.attach(ref, data=staged[0], name=staged[1], media_type=attach.media_type, role=attach.role)
        return True

    def _read_body_file(self, body_file: BodyFile) -> str:
        """The body ``body_file`` names, read under the attach folders' guard (ADR 0058)."""
        return read_body_file(body_file.local_file, self._vault, strip_front_matter=body_file.strip_front_matter)

    def _stage(self, attach: Attach, onto: Entity | str) -> tuple[bytes, str]:
        """The bytes and name ``attach`` would store on ``onto`` (an entity, or the type of one
        about to be created), read and checked against every rule; writes nothing."""
        if isinstance(onto, str):
            existing: list[dict[str, object]] = []
            ref = onto
        else:
            existing = [a.stored() for a in onto.meta.attachments] if onto.meta is not None else []
            ref = onto.ref.anchor
        with attach_arguments():
            data, default = attach_rules.read_local_file(attach.local_file, self._vault)
            name = attach.name or default
            attach_rules.prepare(existing, ref=ref, data=data, name=name, media_type=attach.media_type, role=attach.role)
        return data, name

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
                return deduplicated(self._store.get(existing))
            msg = f"id_exists: {existing.anchor}"
            raise IdExistsError(msg, details={"ref": existing.anchor})
        for uri in self._graph.created_with(type_, fingerprint):
            return deduplicated(self._store.get(parse_uri(uri)))
        return None

    async def _change_each(
        self,
        call: Callable[..., Awaitable[object]],
        items: Sequence[object],
        defaults: Mapping[str, object],
        verb_: Literal["update", "delete"],
        *,
        validate_only: bool = False,
    ) -> ChangeBatchResult:
        """``update(items=…)`` or ``delete(items=…)``: each item an ordinary call of its own, all inside one
        write scope, so the batch is one commit (ADR 0070). A refused item refuses only itself."""
        planned = entity_batch.plan_each(verb_, items, {k: v for k, v in defaults.items() if v is not None})
        outcomes: list[WriteResult | DeleteResult | ItemRefusal] = []
        async with self._store.write():
            for each in planned:
                if each.refusal is not None:
                    outcomes.append(refusal(each.refusal, details=True))
                    continue
                try:
                    outcomes.append(
                        cast("WriteResult | DeleteResult", await call(**each.args, **({"validate_only": True} if validate_only else {})))
                    )
                except A2KayError as exc:
                    outcomes.append(refusal(exc, details=True))
        return ChangeBatchResult(results=outcomes)
