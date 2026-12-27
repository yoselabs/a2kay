"""The update verb of :class:`~a2kay.routers.entity.EntityRouter`: a patch, its checks, a batch of them, and the owner's review."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, overload

from pydantic import ValidationError

from a2kay.core.calls import transcript as transcripts
from a2kay.core.calls.call_context import CLI_PRINCIPAL, base_visibility, current_call
from a2kay.core.events import publish_change
from a2kay.core.typed_errors import (
    InvalidArgumentError,
)
from a2kay.core.version import partial, unseal
from a2kay.core.writes.body_edits import apply_edits
from a2kay.core.writes.write_plan import UpdatePlan, members, plan_update
from a2kay.routers import _base as verb
from a2kay.routers.entity_args import Patch, attach_of, body_change, patch_args, replace_sets
from a2kay.routers.entity_conversation import EntityConversations
from a2kay.routers.entity_support import (
    one_ref,
    previewed_update,
    ref_text,
    refuse_missing_version,
    require_version,
    sha256_of,
    version_of,
)
from a2kay.services import task_trust
from a2kay.services.audit.middleware import audited
from a2kay.services.content_checks import (
    plain_quotes,
)
from a2kay.services.links.resolution import Resolution, unresolved_mentions
from a2kay.services.retired_fields import refuse_retired_fields
from a2kay.wire.models import (
    ActionReview,
    Attach,
    BodyEdit,
    BodyFile,
    ChangeBatchResult,
    WriteResult,
)

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

    from a2kay.core.entity import Entity
    from a2kay.core.sensitivity import Visibility
    from a2kay.core.uri import EntityURI


@dataclass(frozen=True)
class _Save:
    """What a checked update hands the store: resolved fields and members, the patch, the body."""

    fields: dict[str, object]
    added: dict[str, object]
    patch: Patch
    body: str | None
    version: str | None
    force: bool


class EntityUpdates(EntityConversations):
    """Change entities: patch, move, replace a body or a transcript, review an action item."""

    @overload
    async def update(
        self,
        *,
        ref: str,
        review: ActionReview | None = None,
        version: str | None = None,
        title: str | None = None,
        parent: str | None = None,
        fields: dict[str, object] | None = None,
        add: dict[str, object] | None = None,
        remove: dict[str, object] | None = None,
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
        items: list[dict[str, object]],
        title: str | None = None,
        parent: str | None = None,
        fields: dict[str, object] | None = None,
        add: dict[str, object] | None = None,
        remove: dict[str, object] | None = None,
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
        fields: dict[str, object] | None = None,
        add: dict[str, object] | None = None,
        remove: dict[str, object] | None = None,
        replace: list[str] | None = None,
        body: str | None = None,
        edits: list[BodyEdit] | None = None,
        force: bool = False,
        attach: Attach | str | None = None,
        body_file: BodyFile | str | None = None,
        transcript: str | None = None,
        items: list[dict[str, object]] | None = None,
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
            return await self.review(ref=one_ref(ref, "review"), version=version, line_key=request.line_key, decision=request.decision)
        if items is not None:
            sent = {"ref": ref, "version": version, "title": title, "parent": parent, "fields": fields, "add": add, "remove": remove}
            sent |= {"replace": replace, "body": body, "edits": edits, "attach": attach, "body_file": body_file, "transcript": transcript}
            return await self._change_each(
                self.update, items, sent | {"force": force or None, "owner_said": owner_said}, "update", validate_only=validate_only
            )
        return await self._update_one(
            ref=one_ref(ref, "update"),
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
        fields: dict[str, object] | None,
        add: dict[str, object] | None,
        remove: dict[str, object] | None,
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
            refuse_missing_version(add or remove, title, parent, fields, body, edits, attach, body_file, replace, text)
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
            # `version` is checked first, before anything asked of the entity it read, even when
            # nothing but the parent changes: a stale write is `version_conflict` carrying the
            # current entity, whatever else it would be refused for (a2kay-trxm). Only the
            # arguments that need no entity are refused before it.
            version = self._checked_version(current, version, force=force)
            refuse_retired_fields(schema, {**patch.fields, **patch.adding})
            staged = self._stage(attach, current) if attach is not None else None
            kinds = self._ontology.schemas.keys()
            plan = plan_update(schema, current.fields, patch.fields, kinds, linked_names=self._linked_names(address, patch.fields))
            if call is not None and call.principal != CLI_PRINCIPAL:
                self._refuse_lowering(current, plan.sent, new_parent)
            task_trust.refuse_undecided_move(call, address.anchor, current.fields, plan.changed, owner_said)
            resolution, added = self._admit_update(address, current, plan, patch, new_parent=new_parent, visibility=visibility)
            self._refuse_span_clash(address, current, plan.sent, filed=text is not None, visibility=visibility)
            if text is not None:
                self._refuse_shorter_transcript(address, current, text)
            body = self._edited_body(address, current, sent=plan.sent, edits=change.edits, body=body, visibility=visibility)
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
                return previewed_update(address, current, changed=changed, warnings=[*resolution.waits, *added.waits, *earned])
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
            version=partial(version_of(entity)) if change.part else version_of(entity),
            changed=changed,
            warnings=[*resolution.waits, *added.waits, *earned, *(self._same_body(entity, visibility) if body is not None else [])],
            unresolved_mentions=mentions,
            members=members(schema.fields, entity.fields, {**patch.removing, **patch.adding}, kinds),
            body_sha256=sha256_of(entity.body) if change.body_file is not None else None,
        )

    def _checked_version(self, current: Entity, version: str | None, *, force: bool) -> str | None:
        """The ``version`` sent, unsealed, once it is the entity's current one (or ``force``); ``None`` when none was sent."""
        if version is None:
            return None
        unsealed = unseal(version, version_of(current))
        with self._conflict_carries_current():
            require_version(current, unsealed, force=force)
        return unsealed

    def _admit_update(
        self, address: EntityURI, current: Entity, plan: UpdatePlan, patch: Patch, *, new_parent: EntityURI | None, visibility: Visibility
    ) -> tuple[Resolution, Resolution]:
        """What an update sends and what it adds, admitted against the fields: the resolved values, with their waits."""
        above = self._list_above(address.type, new_parent or current.parent)
        resolution = self._admit(
            address.type, plan.sent, visibility=visibility, held=current.fields, checked=plan.changed, under=above, scope=address.anchor
        )
        added = self._admit(address.type, patch.adding, visibility=visibility, held=current.fields, under=above, scope=address.anchor)
        return resolution, added

    def _edited_body(
        self,
        address: EntityURI,
        current: Entity,
        *,
        sent: Mapping[str, object],
        edits: Sequence[tuple[str, str, bool]] | None,
        body: str | None,
        visibility: Visibility,
    ) -> str | None:
        """The body this update stores: the edits applied or the whole body sent, with plain quotes, refused when it adds a broken link."""
        edited = apply_edits(current.body, edits) if edits is not None else body
        stored = plain_quotes(edited) if edited is not None else None
        if stored is not None:
            self._refuse_new_broken_links(address, current, sent, stored, visibility)
        return stored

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
            self._check_composition_or_raise(child_type=address.type, parent_ref=ref_text(new_parent))
            if not dry_run:
                self._store.move(address, parent=new_parent, if_version=None, force=save.force)
            changed = True
        if dry_run:
            return changed or attach is not None, outcome.warnings
        return self._attach_staged(address, attach, staged) or changed, outcome.warnings
