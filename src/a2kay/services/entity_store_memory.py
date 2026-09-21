"""``MemoryEntityStore`` — the same interface, with no filesystem under it.

143 of a2kay's 179 test files build a real vault on disk, because until now there was no
other way to reach a verb: a test about cardinality had to write markdown. This is the
second adapter, and having two is what makes the seam real rather than hypothetical.

**What it is faithful about**, because these are the store's own contract and a test that
cannot exercise them has to go to disk for the wrong reason: key-level patching, comment
preservation through ruamel's ``CommentedMap``, version tokens and the ``if_version``
precondition, idempotent no-op detection, template composition, pattern-resolved paths,
attachment upsert-by-name, and the write scope's mutual exclusion.

**What it deliberately is not.** It derives no index. The graph and search sidecars are
built by walking files, so an in-memory vault has nothing for them to walk — and faking
that would mean a second indexer that could disagree with the real one. A test that needs
backlinks, containment, ``graph.query`` or parent resolution still wants a real vault;
one that needs a document written and read back does not.

Nothing about a document is stored as bytes: entities are kept as the
:class:`~a2kay.core.frontmatter_io.Document` they parse to, so the comment attachments a
real file carries survive here too and a comment-preservation test means something.
"""

from __future__ import annotations

import contextlib
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, override

from a2kay.core import file_pattern as fp
from a2kay.core import version
from a2kay.core.entity import Entity
from a2kay.core.frontmatter_io import Document
from a2kay.core.typed_errors import NotFoundError, ValidationError, VersionConflictError
from a2kay.core.uri import ref as entity_ref
from a2kay.services.entity_attachments import Attachment
from a2kay.services.entity_compose import EntityComposer, now_iso
from a2kay.services.entity_store import AttachmentBytes, AttachmentRef, CreateOutcome, MoveOutcome, SaveOutcome
from a2kay.services.ontology_store import require_type

if TYPE_CHECKING:
    import asyncio
    from collections.abc import AsyncGenerator, Mapping, Sequence
    from contextlib import AbstractAsyncContextManager

    from a2kay.core.schema import EntityType
    from a2kay.core.uri import EntityURI
    from a2kay.services.ontology_store import OntologyStore
    from a2kay.services.validation import ValidationService


@dataclass
class _Held:
    """One entity as this adapter keeps it: the parsed document plus where it would go."""

    doc: Document
    path: str
    attachments: dict[str, bytes] = field(default_factory=dict)


class _TemplateSource(EntityComposer):
    """Composition against templates supplied in memory rather than read from a vault."""

    def __init__(self, ontology: OntologyStore, templates: Mapping[str, Document]) -> None:
        super().__init__(vault=None, ontology=ontology)
        self._templates = dict(templates)

    @override
    def load_template(self, schema: EntityType) -> Document | None:
        return self._templates.get(schema.template) if schema.template else None


class MemoryEntityStore:
    """:class:`~a2kay.services.entity_store.EntityStore` over a dict."""

    def __init__(
        self,
        *,
        ontology: OntologyStore,
        validation: ValidationService,
        instance: str = "memory",
        templates: Mapping[str, Document] | None = None,
    ) -> None:
        import asyncio as _asyncio  # noqa: PLC0415 — a lock is only needed once there is a loop

        self._ontology = ontology
        self._validation = validation
        self._instance = instance
        self._composer = _TemplateSource(ontology, templates or {})
        self._held: dict[str, _Held] = {}
        self._lock: asyncio.Lock = _asyncio.Lock()
        self._minted: dict[str, int] = {}

    # --- the critical section ---------------------------------------------

    def write(self) -> AbstractAsyncContextManager[None]:
        return self._write_scope()

    @contextlib.asynccontextmanager
    async def _write_scope(self) -> AsyncGenerator[None]:
        async with self._lock:
            yield

    # --- reads ------------------------------------------------------------

    def _schema(self, type_: str) -> EntityType:
        return require_type(self._ontology.schemas, type_)

    def _require(self, ref: EntityURI) -> _Held:
        held = self._held.get(str(ref))
        if held is None:
            msg = f"not_found: {ref.type}/{ref.id}"
            raise NotFoundError(msg)
        return held

    @staticmethod
    def _entity(ref: EntityURI, held: _Held) -> Entity:
        return Entity(
            type=ref.type,
            id=ref.id,
            uri=str(ref),
            path=held.path,
            version=version.compute_version(held.doc),
            frontmatter=held.doc.frontmatter,
            body=held.doc.body,
        )

    def get(self, ref: EntityURI) -> Entity:
        return self._entity(ref, self._require(ref))

    def exists(self, ref: EntityURI) -> bool:
        return str(ref) in self._held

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
        minted = id_
        if minted is None and {"id", "n"} & frozenset(fp.placeholders(schema.file_pattern)):
            self._minted[type_] = self._minted.get(type_, 0) + 1
            minted = str(self._minted[type_])
        resolved_id = minted or slug
        if not resolved_id:
            msg = "create requires id or slug"
            raise ValidationError(msg)
        ref = entity_ref(type_, resolved_id)
        if str(ref) in self._held:
            msg = f"id_exists: {type_}/{resolved_id}"
            raise ValidationError(msg, details={"reason": "id_exists"})
        doc = self._composer.compose(
            schema,
            type_=type_,
            id_=resolved_id,
            frontmatter=dict(set),
            body=body,
            params={"parent": parent},
        )
        self._validate_or_raise(type_, doc)
        self._held[str(ref)] = _Held(doc=doc, path=self._path_for(schema, resolved_id, slug, args))
        return CreateOutcome(entity=self.get(ref), emitted=[])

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
        held = self._require(ref)
        dropped = frozenset(unset)

        def patch(current: Document, *, stamp: bool) -> Document:
            fm = {k: v for k, v in current.frontmatter.items() if k not in dropped}
            fm.update(set)
            if stamp:
                fm["updated"] = now_iso()
            return current.with_frontmatter(fm, body=body)

        # Version BEFORE patching: `with_frontmatter` merges into the base map in place,
        # so a patched document compares equal to the one it was derived from.
        before = version.compute_version(held.doc)
        if version.compute_version(patch(held.doc, stamp=False)) == before:
            return SaveOutcome(entity=self._entity(ref, held), changed=False)
        if if_version is not None and not force and if_version != before:
            msg = f"version conflict on {ref.id}"
            raise VersionConflictError(
                msg,
                retryable=True,
                hint="re-read the entity and retry with the fresh version, or pass force=true",
                details={"expected": if_version, "actual": before},
            )
        merged = patch(held.doc, stamp=True)
        self._validate_or_raise(ref.type, merged)
        held.doc = merged
        return SaveOutcome(entity=self._entity(ref, held), changed=True)

    def move(self, ref: EntityURI, *, new_parent: str | None = None, if_version: str | None = None, force: bool = False) -> MoveOutcome:
        held = self._require(ref)
        if if_version is not None and not force and if_version != version.compute_version(held.doc):
            msg = f"version conflict on {ref.id}"
            raise VersionConflictError(msg, retryable=True, details={"expected": if_version})
        old_path = held.path
        if new_parent is not None:
            held.path = f"{new_parent.rstrip('/')}/{old_path.rsplit('/', 1)[-1]}"
        return MoveOutcome(entity=self._entity(ref, held), old_path=old_path)

    def remove(self, ref: EntityURI, *, if_version: str | None = None, force: bool = False) -> None:
        held = self._require(ref)
        if if_version is not None and not force and if_version != version.compute_version(held.doc):
            msg = f"version conflict on {ref.id}"
            raise VersionConflictError(msg, retryable=True, details={"expected": if_version})
        del self._held[str(ref)]

    def write_overlay(self, ref: EntityURI, *, suffix: str, set: Mapping[str, Any] = {}, body: str = "") -> Entity:  # noqa: A002
        held = self._require(ref)
        doc = Document(frontmatter=dict(set), body=body)
        stem, _, _ext = held.path.rpartition(".")
        overlay_path = f"{stem}{suffix}"
        self._held[f"{ref}#overlay"] = _Held(doc=doc, path=overlay_path)
        return Entity(
            type=ref.type,
            id=ref.id,
            uri=str(ref),
            path=overlay_path,
            version=version.compute_version(doc),
            frontmatter=doc.frontmatter,
            body=doc.body,
        )

    # --- attachments ------------------------------------------------------

    def attach(
        self,
        ref: EntityURI,
        *,
        file_path: str | None = None,  # noqa: ARG002 — part of the interface; this adapter reads no files
        data: bytes | None = None,
        name: str | None = None,
        media_type: str | None = None,
        role: str = "supporting",
    ) -> Attachment:
        held = self._require(ref)
        if data is None or name is None:
            msg = "the in-memory store takes bytes directly: pass data and name"
            raise ValidationError(msg)
        held.attachments[name] = data
        entry = Attachment(name=name, media_type=media_type or "application/octet-stream", size=len(data), role=role)
        entries = [dict(e) for e in (held.doc.frontmatter.get("attachments") or []) if isinstance(e, dict)]
        payload = entry.model_dump()
        for i, present in enumerate(entries):
            if str(present.get("name") or "") == name:
                entries[i] = payload
                break
        else:
            entries.append(payload)
        held.doc = held.doc.with_frontmatter({**held.doc.frontmatter, "attachments": entries})
        return entry

    def describe_attachment(self, ref: EntityURI, name: str | None) -> AttachmentRef:
        chosen, data = self._pick(ref, name)
        return AttachmentRef(
            name=chosen,
            media_type=None,
            uri=f"kay://attachment/{ref.type}/{ref.id}/{chosen}",
            filename=chosen,
            size=len(data),
        )

    def read_attachment(self, ref: EntityURI, name: str | None) -> AttachmentBytes:
        located = self.describe_attachment(ref, name)
        _chosen, data = self._pick(ref, name)
        return AttachmentBytes(**located.model_dump(), data=data)

    # --- internals --------------------------------------------------------

    def _pick(self, ref: EntityURI, name: str | None) -> tuple[str, bytes]:
        held = self._require(ref)
        if name is not None:
            if name not in held.attachments:
                msg = f"no_attachment: {ref.type}/{ref.id} name={name!r}"
                raise NotFoundError(msg, details={"reason": "no_attachment"})
            return name, held.attachments[name]
        if len(held.attachments) != 1:
            msg = f"ambiguous_attachment: {ref.type}/{ref.id} has {len(held.attachments)} attachments"
            raise ValidationError(msg, details={"reason": "ambiguous_attachment"})
        only = next(iter(held.attachments))
        return only, held.attachments[only]

    def _path_for(self, schema: EntityType, id_: str, slug: str | None, args: Mapping[str, Any]) -> str:
        """The path the entity WOULD have. Resolved by the real pattern engine, so a test
        can assert on placement without a vault existing."""
        resolved = {"id": id_, "n": id_, "slug": slug or id_, **dict(args)}
        try:
            return fp.resolve(schema.file_pattern, resolved)
        except (KeyError, ValueError):
            return f"{schema.name}/{id_}.md"

    def _validate_or_raise(self, type_: str, doc: Document) -> None:
        result = self._validation.validate_entity(Entity.from_document(type_, doc))
        if result.is_block:
            reason = result.errors[0].reason if result.errors else "validation_block"
            raise ValidationError(f"{result.errors[0].check}:{reason}" if result.errors else reason, details={"reason": reason})


__all__ = ["MemoryEntityStore"]
