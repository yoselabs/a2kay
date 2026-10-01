"""``EntityStore`` — the interface every entity storage satisfies.

The vault's ``.md`` file is the only complete copy of an entity. ``graph.duckdb`` is a
partial projection of its frontmatter and ``search.duckdb`` a lossy chunk index; neither
can reconstruct one. So reads split by cost, and this is the half that opens the
document: every read of an entity's content, and every write of any kind.

**What it owns.** Every ``Path``. Pattern resolution, template loading, composition,
atomic writes, the version precondition, the keyed merge of inline items, id minting,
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

**Two adapters, one interface.** :class:`~a2kay.services.files.store.VaultEntityStore`
over the filesystem — the file storage, which alone knows how an entity looks on disk
(ADR 0036) — and :class:`~a2kay.services.entity_store_memory.MemoryEntityStore` for
tests, which is what lets a test about cardinality stop writing markdown.
"""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, Any, Protocol

from pydantic import BaseModel, ConfigDict

from a2kay.core.entity import Entity
from a2kay.core.json_util import json_fallback

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence
    from contextlib import AbstractAsyncContextManager

    from a2kay.core.schema import EntityType
    from a2kay.core.uri import EntityURI
    from a2kay.services.files.attachments import Attachment


def item_keys(schema: EntityType) -> dict[str, str]:
    """``{field: key}`` for every ``list[<inline kind>]`` field — what ``save`` merges by key."""
    return {f.name: f.item_key for f in schema.fields if f.item_key is not None}


def conflict_current(entity: Entity) -> dict[str, Any]:
    """The current entity as a ``version_conflict`` carries it: JSON-safe, so the caller
    can redo its edit from the refusal without another read."""
    frontmatter = json.loads(json.dumps(dict(entity.frontmatter), default=json_fallback))
    return {"frontmatter": frontmatter, "body": entity.body, "version": entity.version}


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

        The write scope (server-owned-history D1): the scope is the verb, not
        the call: a ``create`` composes, writes, stores an attachment, emits companions
        and re-indexes, and per-call locking would let another writer land between any
        two of those.
        """
        ...


__all__ = [
    "AttachmentBytes",
    "AttachmentRef",
    "CreateOutcome",
    "EntityStore",
    "MoveOutcome",
    "SaveOutcome",
]
