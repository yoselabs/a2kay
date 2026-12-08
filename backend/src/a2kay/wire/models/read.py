"""``read``: one entity as it comes back, its links, attachments and meta."""

from __future__ import annotations

from typing import ClassVar, Literal, override

from pydantic import BaseModel, Field, SerializerFunctionWrapHandler, model_serializer, model_validator

from a2kay.wire.models.find import RefTitle
from a2kay.wire.models.lean import Lean, Sensitivity, drop_none, kind_and_id, stubbed


class OutlineEntry(BaseModel):
    # One section a budgeted read left out: its `id` goes back as `section`.
    id: str
    heading: str
    level: int  # 1-6 for a heading; 0 for a ``lines:A-B`` part
    chars: int


class LinkRow(Lean, BaseModel):
    """One authored link of a read entity (mcp-wire-v2 D19).

    ``dir`` is ``out`` for a link the entity holds, ``in`` for one held to it. ``edge`` is
    the link field's name, or ``mention`` for a body wikilink. ``ref`` is null while the
    link waits for its target; ``title`` is then the text as written. ``text`` is a
    mention's wikilink source, so a client matches each body link to its row (the agent wire leaves it out
    where it is the ref and a label, which the body holds).
    """

    _OMIT: ClassVar[tuple[str, ...]] = ("text", "children", "sensitivity")

    ref: str | None
    title: str | None = None
    edge: str = Field(min_length=1)
    dir: Literal["in", "out"]
    text: str | None = None
    children: int | None = None
    #: Set when the other end is private or restricted; withheld, the row is a stub.
    sensitivity: Sensitivity | None = None

    @override
    @model_serializer(mode="wrap")
    def _drop_absent(self, handler: SerializerFunctionWrapHandler):
        return stubbed(drop_none(handler(self), self._OMIT))


class ProjectionInfo(Lean, BaseModel):
    """One attachment's projection (ADR 0054): ``pending``, ``done`` (``file`` is its Markdown,
    read with ``attachment(format="text")``), ``failed``, or ``none`` (no converter reads it)."""

    _OMIT: ClassVar[tuple[str, ...]] = ("file", "engine", "fidelity", "reason")

    status: str
    file: str | None = None
    engine: str | None = None
    fidelity: str | None = None
    reason: str | None = None


class AttachmentInfo(Lean, BaseModel):
    """One attachment of an entity, as a read shows it; ``attachment`` gets its bytes.
    ``sha256`` is the recorded hash of its bytes, absent for an entry recorded before hashes.
    ``projection`` is absent for a text file, which reads as itself."""

    _OMIT: ClassVar[tuple[str, ...]] = ("sha256", "projection")

    name: str
    media_type: str
    size: int
    role: str
    sha256: str | None = None
    projection: ProjectionInfo | None = None


class EntityMeta(Lean, BaseModel):
    """What the server keeps about an entity: never a field, never written as one.

    ``version`` is what a later ``update`` passes; ``truncated`` says the body is its lead and an outline.
    """

    _OMIT: ClassVar[tuple[str, ...]] = ("created", "updated", "truncated", "aspects", "effective_trust")

    created: str | None = None
    updated: str | None = None
    version: str = ""
    attachments: list[AttachmentInfo] = []
    #: The aspects the entity's fields attach (``crm.contact``), names only; ``read(aspect=…)`` has their fields.
    aspects: list[str] | None = None
    truncated: bool | None = None
    #: ``low`` when the claim cites, directly or through its evidence, a record marked ``trust: low``;
    #: derived on every read and never written, absent for a normal claim (``services/effective_trust.py``).
    effective_trust: Literal["low"] | None = None


class BodySize(BaseModel):
    """What ``read(ref, outline=true)`` says of a body's size instead of sending it (a2kay-6x01.5):
    its line count and its length in characters."""

    lines: int
    chars: int


class EntityRead(Lean, BaseModel):
    """One entity as ``read`` returns it, on every surface (mcp-wire-v2 D3, D19).

    ``type`` and ``id`` are in the ``ref``: the wire leaves them out, and a read back takes them from it.
    ``fields`` are the effective fields (defaults filled, a link as ``{ref, title}``),
    without ``title`` and without any server-owned key. ``ancestors`` is the containment
    chain, root first, the parent last. ``links`` lists up to 20 authored links in and
    out that no field shown holds (an outgoing link a field holds is read there, once); ``link_counts``
    totals them per ``<dir>:<type>:<edge>`` when any was left out, and ``links_cut`` says how many rows the cap left out.
    A read of one ``section`` is lean: no ``fields``, ``ancestors``, ``links`` or counts. A
    ``outline`` read is leaner still: the body's size and outline in place of the body.
    """

    _OMIT: ClassVar[tuple[str, ...]] = (
        "title",
        "handle",
        "section",
        "aspect",
        "size",
        "outline",
        "link_counts",
        "links_cut",
        "sensitivity",
        "withheld_fields",
        "omitted_fields",
        "source_line_gone",
    )
    #: What a read of one section leaves out: the plain read carried them (read-fits-a-client D5).
    _SECTION_OMITS: ClassVar[tuple[str, ...]] = ("ancestors", "fields", "links")

    ref: str = Field(min_length=1)
    #: The kind and id of ``ref``, taken from it when not given; never on the wire.
    type: str = ""
    id: str = ""
    #: The number people use for it under its parent, formatted (``ADR 0007``), when its kind keeps one.
    handle: str | None = None
    title: str | None = None
    #: The section this read returns, when it is one; it then carries no fields, ancestors or links.
    section: str | None = None
    #: The aspect this read returns the fields of, when it is one: no body, ancestors or links.
    aspect: str | None = None
    #: The entity's effective level, when it is private or restricted (the call opted in).
    sensitivity: Sensitivity | None = None
    #: Fields declared sensitive above what the call may see, left out of ``fields``.
    withheld_fields: list[str] | None = None
    #: Fields a plain read leaves out for size (``extra``: what a migration kept and no kind
    #: declares; the fields of a plugin no longer installed); ``section="*"`` returns them.
    omitted_fields: list[str] | None = None
    ancestors: list[RefTitle] = []
    fields: dict[str, object] = {}  # arbitrary vault YAML — A2K-NO-DICT-STR-ANY disabled by design
    body: str = ""
    #: In place of the body, on an outline read: its lines and characters.
    size: BodySize | None = None
    meta: EntityMeta = EntityMeta()
    outline: list[OutlineEntry] | None = None
    links: list[LinkRow] = []
    link_counts: dict[str, int] | None = None
    #: How many link rows past the cap ``links`` leaves out; absent when none were (a child is in ``link_counts``, not here).
    links_cut: int | None = None

    source_line_gone: bool | None = None

    @model_validator(mode="before")
    @classmethod
    def _from_ref(cls, data: object) -> object:
        return kind_and_id(data)

    @override
    @model_serializer(mode="wrap")
    def _drop_absent(self, handler: SerializerFunctionWrapHandler):
        data = drop_none(handler(self), self._OMIT)
        if isinstance(data, dict):
            data.pop("type", None)
            data.pop("id", None)
        if (self.section is not None or self.size is not None) and isinstance(data, dict):
            for key in self._SECTION_OMITS:
                data.pop(key, None)
        if self.size is not None and isinstance(data, dict):
            data.pop("body", None)
        if self.aspect is not None and isinstance(data, dict):
            for key in ("ancestors", "links"):
                data.pop(key, None)
        return data


class LinkRead(BaseModel):
    """A link field value as a read returns it (links-as-values D4).

    ``ref`` is the target's ``type/id`` as the graph binds it now, ``None`` while the link
    waits. ``title`` is the target's current title, else the text as written; optional, so
    a reader that may not see a target's title can be handed none.
    """

    ref: str | None
    title: str | None = None
    #: Set when the target is private or restricted; withheld, the title is left out.
    sensitivity: Sensitivity | None = None

    @model_serializer(mode="wrap")
    def _stub(self, handler: SerializerFunctionWrapHandler):
        return stubbed(drop_none(handler(self), ("sensitivity",)))
