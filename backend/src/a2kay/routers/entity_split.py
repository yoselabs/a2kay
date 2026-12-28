"""The split verb of :class:`~a2kay.routers.entity.EntityRouter`: one recording cut into several conversations."""

from __future__ import annotations

import hashlib
from typing import TYPE_CHECKING

from pydantic import ValidationError

from a2kay.core.calls import conversation_split
from a2kay.core.calls import transcript as transcripts
from a2kay.core.calls.call_context import base_visibility, current_call
from a2kay.core.entity import parse_timestamp
from a2kay.core.typed_errors import (
    ConflictError,
    InvalidArgumentError,
)
from a2kay.core.uri import parse as parse_uri
from a2kay.core.uri import ref as entity_ref
from a2kay.core.version import unseal
from a2kay.routers import _base as verb
from a2kay.routers.entity_support import (
    SPOKE,
    require_version,
    version_of,
)
from a2kay.routers.entity_update import EntityUpdates
from a2kay.services.audit.middleware import audited
from a2kay.vaultfiles.attachments import _MAX_ATTACHMENT_BYTES
from a2kay.wire.models import (
    SplitPart,
    SplitResult,
)

if TYPE_CHECKING:
    from collections.abc import Sequence

    from a2kay.core.entity import Entity
    from a2kay.core.sensitivity import Visibility
    from a2kay.core.uri import EntityURI


def _split_parts(parts: Sequence[object]) -> list[dict[str, object]]:
    """The parts of a split as plain dicts, a CLI or API caller having sent them as JSON."""
    try:
        return [SplitPart.model_validate(p).model_dump(exclude_none=True) for p in parts]
    except ValidationError as exc:
        msg = f"invalid_argument: a part names at, title, projects, people, companies and thread only ({exc.error_count()} problems)"
        raise InvalidArgumentError(msg, details={"argument": "parts"}) from None


class EntitySplits(EntityUpdates):
    """Cut one conversation into parts."""

    @verb.write(name="entity_split", surfaces=SPOKE, destructive=True, idempotent=True)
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
                return SplitResult(ref=address.anchor, version=version_of(current), changed=False, parts=[address.anchor, *repeat])
            planned = self._split_plan(address, current, sent)
            later = [f"conversation/{p.id}" for p in planned.later]
            if version is None:
                msg = "invalid_argument: split needs the conversation's version from read"
                raise InvalidArgumentError(msg, details={"argument": "version"})
            with self._conflict_carries_current():
                require_version(current, unseal(version, version_of(current)), force=False)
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
                    ref=address.anchor, version=version_of(current), changed=True, validate_only=True,
                    parts=[address.anchor, *later],
                )  # fmt: skip
            written = await self._split_write(address, version, planned)
            await self._close_split_asks(address, visibility)
        return SplitResult(ref=address.anchor, version=written, changed=True, parts=[address.anchor, *later])

    def _split_plan(self, address: EntityURI, current: Entity, parts: list[dict[str, object]]) -> conversation_split.Plan:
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
        return version_of(self._store.get(address))

    async def _close_split_asks(self, address: EntityURI, visibility: Visibility) -> None:
        """Delete the split questions about this conversation: answered, they have done their work; the answer is now
        `split_decision` on every part, so nothing asks again."""
        for uri in sorted(self._graph.match_uris(type_="ask", backlinks_of=str(address), visibility=visibility)):
            ask = parse_uri(uri)
            if self._store.get(ask).fields.get("asked_by") == conversation_split.SPLIT_ASKER:
                await self.delete(ref=ask.anchor, force=True)
