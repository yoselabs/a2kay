"""The wire contract: what a verb returns, named once.

Typed returns give MCP clients richer tool-output schemas than raw dicts. These models
live BELOW the verb layer, not beside it, because more than the routers have to name
the shape a verb returns: the job runtime declares them to rehydrate a subprocess
result, and `services/discovery/sections.py` and `services/sync.py` build them directly. While
they lived in `routers/`, a service could only name a verb's return type by importing
the verb — six upward imports for models that depend on nothing but pydantic.

Nothing here imports an a2kay module at all — pydantic and typing only. That is what
lets `services` name a verb's return type without depending on verbs; keep it that way.

The two ``frontmatter`` fields carry arbitrary vault YAML — their ``dict[str, Any]``
looseness is the contract (same justification as ``document.Document``);
the no-dict-str-any lint is disabled in the lint target for this reason.
"""

from __future__ import annotations

import builtins
from typing import Any, ClassVar, Literal, override

from page_tsv import Page
from pydantic import BaseModel, ConfigDict, Field, SerializerFunctionWrapHandler, model_serializer, model_validator

# Alias so ``AttachmentResult.bytes`` (a field named ``bytes``, which shadows the
# builtin once it has a default) keeps a resolvable type annotation.
_Bytes = bytes

# --- ontology ---------------------------------------------------------------


def _stubbed(data: Any) -> Any:
    """A sensitive entity's row with no title is a stub: ``title`` left out, not ``null``."""
    if isinstance(data, dict) and data.get("sensitivity") is not None and data.get("title") is None:
        data.pop("title", None)
    return data


def _drop_none(data: Any, keys: tuple[str, ...]) -> Any:
    """``data`` without those of ``keys`` whose value is ``None``: absent, not ``null``, on the wire."""
    if isinstance(data, dict):
        for key in keys:
            if data.get(key) is None:
                data.pop(key, None)
    return data


class TypeSummary(BaseModel):
    """One row of `ontology.list` — the menu an agent reads before asking for a type.

    A model rather than a bare dict because the list view derives its columns from
    the row model: a dict gets whatever order it happened to be built in, and gains
    or loses a column the moment a caller adds a key.
    """

    name: str
    file_pattern: str
    #: ``container`` when entities of the kind can hold others, else ``leaf`` (the web UI shows a tree only for the former).
    shape: Literal["leaf", "container"]


class IdView(BaseModel):
    """What a kind's id is (ADR 0050): ``type`` number|slug|date|instant|given."""

    type: str


class HandleView(BaseModel):
    """How a kind is numbered inside its parent (ADR 0050): ``format`` holds ``{n}``; ``scope`` is ``parent``."""

    format: str
    scope: str


class UiField(BaseModel):
    """One field of a kind as the web UI draws it (ontology.ui, ADR 0082)."""

    name: str
    #: What the value is: ``string``, ``int``, ``datetime``, ``bool``, ``object``, ``link`` or ``inline``.
    type: str
    #: A list or set of that type.
    many: bool = False
    #: The kinds a ``link`` field points to; an empty list is ``any``; ``None`` for a field that is not a link.
    link_to: list[str] | None = None
    enum: list[str] | None = None
    #: Lifecycle classes over the enum's values (``live``, ``done``): class name to values.
    classes: dict[str, list[str]] | None = None
    required: bool = False
    #: A unit the type cannot say (``duration`` for seconds), from the field's ``ui`` hint.
    format: str | None = None


class UiIncoming(BaseModel):
    """A field of another kind that links to this kind: ``conversation.people`` for a person."""

    kind: str
    field: str


class UiKind(BaseModel):
    """One kind as the web UI needs it: what it holds, how it is timed and summarized, and who links to it."""

    name: str
    #: ``inline`` kinds (an action item) live inside their owner's file and have no page of their own.
    storage: Literal["file", "inline"] = "file"
    group: str = ""
    shape: Literal["leaf", "container"]
    parents: list[str] = Field(default_factory=list)
    children: list[str] = Field(default_factory=list)
    #: The datetime field(s) holding when an entity happened (the kind's domain time).
    time: list[str] = Field(default_factory=list)
    summary: list[str] = Field(default_factory=list)
    fields: list[UiField] = Field(default_factory=list)
    incoming: list[UiIncoming] = Field(default_factory=list)
    #: The kind's ``ui`` hints as written (``order``, ``together``, ``hide``, ``options``, ``queue``); absent: none.
    ui: dict[str, Any] | None = None


class UiModel(BaseModel):
    """The whole ontology as the web UI reads it (ontology.ui): every kind, with its links in both directions."""

    kinds: list[UiKind] = Field(default_factory=list)


class TypeDescription(BaseModel):
    """The EntityType-derived description of a registered type (ontology.describe)."""

    name: str
    id: IdView
    handle: HandleView | None = None
    file_pattern: str
    # Where an entity created with no parent goes, when the kind may also nest (ontology-v2 D9).
    root_pattern: str | None = None
    # Declared file shape (shape-and-convert): "leaf" | "container".
    shape: str
    # Every field, defined as `intro(kinds=[…])` defines it (ontology-engine): nothing dropped.
    fields: list[KindField] = []
    time: list[str] = []
    summary: list[str] = []
    unique: list[str] = []
    # The kinds this one may live under, and the kinds that may live under it.
    parents: list[str] = []
    children: list[str] = []
    on_create_emit: list[str] = []
    # What is required while a field has a value (ontology-v2 D9), as the kind declares it.
    conditions: list[dict[str, Any]] = []
    cardinality_per_instance: int | None = None
    validation_overrides: dict[str, str] = {}
    # One-line trigger describing when to reach for this type (lean-ontology D-4).
    when_to_use: str = ""
    # How an entity of this kind is usually written (kinds-without-templates).
    guidance: str = ""
    # What the body is for, as authored (expected|none|optional); when it may stay empty is a condition's `body: optional`.
    body: str | None = None
    #: Hints for the owner UI as authored (ADR 0082); absent: none.
    ui: dict[str, Any] | None = None
    # The ingestion-constitution slice relevant to this type: the `global` rules plus
    # any scoped section whose heading matches a field this type declares. Read-only
    # prose sourced from `.a2kay/constitution.md`; null when absent (ingestion-constitution).
    constitution: str | None = None


class ConstitutionSetResult(BaseModel):
    """What ``ontology constitution_set`` returns: whether the constitution changed."""

    changed: bool


class DeletedType(BaseModel):
    deleted: str


class CheckEntry(BaseModel):
    check: str
    reason: str


class TypeValidation(BaseModel):
    severity: str | None
    warnings: list[CheckEntry] = []
    errors: list[CheckEntry] = []


# --- entity -----------------------------------------------------------------

#: A sensitive level as the wire shows it (entity-sensitivity). Normal is absence: the
#: member is left out, never ``null`` or ``"normal"``.
Sensitivity = Literal["private", "restricted"]


class _Lean(BaseModel):
    """A wire model that leaves out its optional members while they are unset.

    ``_OMIT`` names the members that are absent rather than ``null`` on the wire. A
    member whose ``null`` means something (a waiting link's ``ref``) is not listed.
    """

    _OMIT: ClassVar[tuple[str, ...]] = ()

    @model_serializer(mode="wrap")
    def _drop_absent(self, handler: SerializerFunctionWrapHandler):
        return _drop_none(handler(self), self._OMIT)


def _kind_and_id(data: Any) -> Any:
    """``data`` with the ``type`` and ``id`` its ``ref`` says, where the wire left them out (a2kay-rded)."""
    if isinstance(data, dict) and isinstance(ref := data.get("ref"), str) and "/" in ref:
        type_, id_ = ref.split("/", 1)
        return {**data, "type": data.get("type") or type_, "id": data.get("id") or id_}
    return data


class RefTitle(_Lean):
    """An entity named by its ``type/id`` ref and its title; ``children`` when it holds any.

    ``sensitivity`` is set when the entity is private or restricted; a withheld one is a stub,
    its ``title`` left out (entity-sensitivity D9)."""

    _OMIT: ClassVar[tuple[str, ...]] = ("children", "sensitivity")

    ref: str = Field(min_length=1)
    title: str | None = None
    children: int | None = None
    sensitivity: Sensitivity | None = None

    @override
    @model_serializer(mode="wrap")
    def _drop_absent(self, handler: SerializerFunctionWrapHandler):
        return _stubbed(_drop_none(handler(self), self._OMIT))


class Passage(_Lean):
    """Where a text query matched inside an entity: the section ``read(ref, section)``
    opens, and the words around the match. No section for a frontmatter statement; in an
    attachment's text, ``attachment`` names it, read with ``attachment(format="text")``."""

    _OMIT: ClassVar[tuple[str, ...]] = ("section", "attachment")

    section: str | None = None
    text: str
    attachment: str | None = None


class Neighbour(_Lean):
    """An entity linked to a row, the edge that links them (a field, ``mention``,
    ``contained_in``) and which way it points: ``out`` from the row (the row is
    ``contained_in`` it), ``in`` to the row (it is ``contained_in`` the row)."""

    _OMIT: ClassVar[tuple[str, ...]] = ("title",)

    ref: str = Field(min_length=1)
    title: str | None = None
    #: The kind of ``ref``; never on the wire, where the ref says it.
    type: str
    edge: str = Field(min_length=1)
    dir: Literal["in", "out"]

    @model_validator(mode="before")
    @classmethod
    def _from_ref(cls, data: Any) -> Any:
        return _kind_and_id(data)

    @override
    @model_serializer(mode="wrap")
    def _drop_absent(self, handler: SerializerFunctionWrapHandler):
        data = _drop_none(handler(self), self._OMIT)
        if isinstance(data, dict):
            data.pop("type", None)
        return data


class EntityRow(_Lean):
    """One entity as ``find`` lists it: who it is, when it happened, and how it matched.

    ``when`` is its domain time at its precision, with ``when_source`` ``created`` when the kind
    declares a time field and the entity's was empty; a kind with none has ``created`` for its time,
    which says nothing more. ``summary`` is the kind's declared one-line summary, without the fields
    held at their default. ``match``, ``hits``, ``passages`` (at most two, each with the section ``read``
    opens) and ``related`` (at most three other hits of the query it links to; a neighbour the query did
    not find is in the ``read``) are set when the query had ``text``; ``alias`` on a ``name`` row an alias
    found. ``derived_from`` is the ref of the entity that holds an inline item.

    ``type`` and ``id`` are in the ``ref``: a row never sends ``id``, and one read back (a job over the
    spoke) takes both from it. A ``compact`` row (``find(rows="compact")``, a2kay-6x01.5) is ``ref``,
    ``title`` and ``status`` alone, with ``fields`` when columns were asked for and ``sensitivity`` on a
    stub. On a text query it also keeps ``type``, ``match`` and ``missing``, so a name row is told from a
    related one (a2kay-6x01.32).
    """

    _OMIT: ClassVar[tuple[str, ...]] = (
        "title",
        "status",
        "when",
        "when_source",
        "derived_from",
        "summary",
        "children",
        "match",
        "alias",
        "hits",
        "missing",
        "weak",
        "passages",
        "related",
        "sensitivity",
        "withheld",
        "fields",
        "handle",
    )

    ref: str = Field(min_length=1)
    #: The kind and id of ``ref``, taken from it when not given. The wire leaves them to it, but for
    #: ``type`` on a compact row of a text query: a non-empty ``type`` given is a ``type`` sent.
    type: str = ""
    id: str = ""
    #: The number people use for it under its parent, formatted (``ADR 0007``), when its kind keeps one.
    handle: str | None = None
    title: str | None = None
    #: Set when the row is private or restricted — shown only to a call that opted in.
    sensitivity: Sensitivity | None = None
    #: A private match the call was not shown: this row names it (``ref``, ``title``) so it can be linked, and carries nothing else.
    withheld: bool | None = None
    when: str | None = None
    when_source: str | None = None
    derived_from: str | None = None
    summary: str | None = None
    # How many entities it directly contains, when it contains any.
    children: int | None = None
    match: SearchMatch | None = None
    #: A ``related`` row the reranker rated under the floor: kept, never dropped (a2kay-ba8o.61).
    weak: bool | None = None
    #: The alias a ``name`` row was found by (``P168`` finds ``research/166``); absent when
    #: its ref, id or title was.
    alias: str | None = None
    hits: int | None = None
    #: The words of the text a ``partial`` row does not hold (it holds most of the others).
    missing: list[str] | None = None
    passages: list[Passage] | None = None
    related: list[Neighbour] | None = None
    #: The values of the columns ``find(fields=[…])`` asked for; a field the entity holds
    #: nothing for is left out. One value is a string, several are a list.
    fields: dict[str, str | list[str]] | None = None
    #: The entity's ``status``, on a compact row only; a full row asks for it as a column.
    status: str | None = None
    #: Whether the wire carries ``type``: set by a ``type`` given. Never itself on the wire.
    with_type: bool = Field(default=False, exclude=True)

    @model_validator(mode="before")
    @classmethod
    def _from_ref(cls, data: Any) -> Any:
        """``type`` and ``id`` come from the ref; a non-empty ``type`` given (a compact text row, or one read back) stays sent."""
        if isinstance(data, dict) and "with_type" not in data:
            return _kind_and_id({**data, "with_type": bool(data.get("type"))})
        return _kind_and_id(data)

    @override
    @model_serializer(mode="wrap")
    def _drop_absent(self, handler: SerializerFunctionWrapHandler):
        data = _drop_none(handler(self), self._OMIT)
        if isinstance(data, dict):
            data.pop("id", None)
            if not self.with_type:
                data.pop("type", None)
        return data


class FacetValue(BaseModel):
    """One value and how many matches hold it; ``title`` names a link value's entity."""

    value: str | None
    count: int
    title: str | None = None

    @model_serializer(mode="wrap")
    def _drop_absent(self, handler: SerializerFunctionWrapHandler):
        return _drop_none(handler(self), ("title",))


class Facets(BaseModel):
    """Counts of the whole match set by one field (one of ``find(counts=[…])``).

    ``truncated`` is set when more values exist than ``values`` lists: the counts of a
    single-valued field then add up to less than ``total``."""

    field: str
    values: list[FacetValue] = []
    truncated: bool | None = None

    @model_serializer(mode="wrap")
    def _drop_absent(self, handler: SerializerFunctionWrapHandler):
        return _drop_none(handler(self), ("truncated",))


class NameGuess(BaseModel):
    """A did-you-mean: an entity whose title or alias is close to a name that matched nothing."""

    ref: str = Field(min_length=1)
    name: str


class FindPage(Page[EntityRow]):
    """A ``find`` page: the rows, the cursor, how many match in all, and the counts by field.

    ``total`` counts the entities that match (with ``text``: the ``name`` and ``text`` rows).
    ``related`` counts the ``related`` rows this page carries after them: similar entities
    from a capped pool, never a population, so never part of ``total``. ``withheld`` counts
    the private matches left out because the call did not opt in; restricted ones are never
    counted (entity-sensitivity D7). ``undeclared`` names, per ``where`` field, the kinds in
    scope with entities that do not declare it, so none of theirs could match. ``filter``,
    on a page that matched nothing (``total`` 0), says how each argument was read. ``semantic``,
    on a text page, says the meaning leg is ``off`` (no chunk embedded yet) or ``partial`` (some
    not yet): the ranking is then mostly keywords. It is absent once every chunk is embedded.
    ``rerank: warming`` says the related rows keep the fused order because serve is still loading the
    rerank models (a2kay-6x01.43); it is absent once they are loaded. ``rerank: off`` says no reranker ran, so no related row
    was checked against the floor. ``weak`` counts the related rows the reranker rated under it; each is kept
    and marked ``weak: true`` (a2kay-ba8o.61)."""

    total: int = 0
    related: int | None = None
    #: How many ``related`` rows carry ``weak: true``.
    weak: int | None = None
    counts: list[Facets] | None = None
    withheld: int | None = None
    undeclared: dict[str, list[str]] | None = None
    filter: dict[str, Any] | None = None
    semantic: Literal["off", "partial"] | None = None
    rerank: Literal["warming", "off"] | None = None
    #: ``withheld`` split by kind, so an agent can tell an absent name from one the call may not see.
    withheld_kinds: dict[str, int] | None = None
    #: A one-word text that matches nothing says so here, and lists no rows only close in meaning (a2kay-ba8o.7).
    note: str | None = None
    #: The closest titles and aliases to that word, best first, when any is close enough.
    did_you_mean: list[NameGuess] | None = None
    #: A several-word text that matches nothing: per word, how many items hold it (0: the vault does not know it).
    words: dict[str, int] | None = None

    @model_serializer(mode="wrap")
    def _drop_absent(self, handler: SerializerFunctionWrapHandler):
        absent = ("next_cursor", "related", "weak", "counts", "withheld", "undeclared", "filter", "semantic", "rerank")
        return _drop_none(handler(self), (*absent, "withheld_kinds", "note", "did_you_mean", "words"))


#: How ``search`` ranks: ``hybrid`` fuses keyword and embedding hits; ``lex`` is keyword
#: only, and never loads the embedding model.
SearchMode = Literal["hybrid", "lex"]
SearchMatch = Literal["name", "text", "partial", "related"]


class EdgeRow(BaseModel):
    """One edge for ``graph.edges`` — opts items into page-tsv encoding."""

    source_uri: str
    edge_type: str
    target_uri: str | None = None
    text: str
    origin: str


class RecentRow(BaseModel):
    """One entity for ``graph.recent``: when it was made and last written, and which it is.

    ``change`` is ``new`` for an entity written once and ``changed`` once it was written again.
    """

    ref: str = Field(min_length=1)
    type: str
    title: str | None = None
    change: Literal["new", "changed"]
    created: str | None = None
    updated: str | None = None


class OutlineEntry(BaseModel):
    # One section a budgeted read left out: its `id` goes back as `section`.
    id: str
    heading: str
    level: int  # 1-6 for a heading; 0 for a ``lines:A-B`` part
    chars: int


class LinkRow(_Lean):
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
        return _stubbed(_drop_none(handler(self), self._OMIT))


class ProjectionInfo(_Lean):
    """One attachment's projection (ADR 0054): ``pending``, ``done`` (``file`` is its Markdown,
    read with ``attachment(format="text")``), ``failed``, or ``none`` (no converter reads it)."""

    _OMIT: ClassVar[tuple[str, ...]] = ("file", "engine", "fidelity", "reason")

    status: str
    file: str | None = None
    engine: str | None = None
    fidelity: str | None = None
    reason: str | None = None


class AttachmentInfo(_Lean):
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


class EntityMeta(_Lean):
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


class EntityRead(_Lean):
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
    fields: dict[str, Any] = {}  # arbitrary vault YAML — A2K-NO-DICT-STR-ANY disabled by design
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
    def _from_ref(cls, data: Any) -> Any:
        return _kind_and_id(data)

    @override
    @model_serializer(mode="wrap")
    def _drop_absent(self, handler: SerializerFunctionWrapHandler):
        data = _drop_none(handler(self), self._OMIT)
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
        return _stubbed(_drop_none(handler(self), ("sensitivity",)))


class UnresolvedMention(BaseModel):
    """A body ``[[…]]`` of the written entity that binds to nothing, or to several."""

    text: str
    candidates: list[LinkRead] = []


class WriteResult(_Lean):
    """What ``update`` returns. ``changed`` is part of the contract, not a convenience.

    An agent re-sending content it already sent is ordinary, and without this flag it is
    indistinguishable from a real edit — the caller cannot tell whether its write did
    anything, so neither can anything it reports to. A returned handle that cannot say
    whether it changed something is incomplete (AGENTS.md §2).
    """

    _OMIT: ClassVar[tuple[str, ...]] = ("body_sha256", "validate_only")

    ref: str
    version: str
    changed: bool = True
    #: True when the call sent ``validate_only``: every check ran, nothing was written (a2kay-sdz9).
    validate_only: bool | None = None
    warnings: list[str] = []
    unresolved_mentions: list[UnresolvedMention] = []
    #: Each set the update's ``add``/``remove`` named, by dotted path, with its members after
    #: the write: a link as its ref, an inline item as its key, a string as itself.
    members: dict[str, list[str]] = {}
    #: The SHA-256 of the body as stored, when the write read it from a ``body_file``: what the
    #: agent checks to know the file landed whole without reading it back.
    body_sha256: str | None = None


class ActionReview(BaseModel):
    """One action-item decision."""

    model_config = ConfigDict(extra="forbid")

    line_key: str
    decision: Literal["confirmed", "waiting", "done", "not_mine", "dismissed"]


class SplitPart(BaseModel):
    """One call of a recording being split (a2kay-ba8o.65). The first part is the original conversation, and needs
    no ``at``; each next one starts at ``at`` (``HH:MM:SS`` into the recording) and needs a ``title``. Its own links."""

    model_config = ConfigDict(extra="forbid")

    at: str | None = None
    title: str | None = None
    projects: list[str] | None = None
    people: list[str] | None = None
    companies: list[str] | None = None
    thread: str | None = None


class SplitResult(WriteResult):
    """The conversations a recording became, in order: the original first. ``changed`` is false for a repeat."""

    _OMIT: ClassVar[tuple[str, ...]] = ("body_sha256", "validate_only")

    parts: list[str]


class ActionReviewResult(WriteResult):
    """The reviewed conversation and its existing or newly created task."""

    _OMIT: ClassVar[tuple[str, ...]] = ("body_sha256", "task")

    decision: Literal["confirmed", "waiting", "done", "not_mine", "dismissed"]
    task: RefTitle | None = None


class Candidate(_Lean):
    """An entity a create of a ``novelty`` kind may repeat (ADR 0055): its ref and title, when it
    happened and who said it, how well its title matches, by which tier, and what the two share
    (the speaker field, ``about``, ``parent``). Advice for the agent; the server never merges."""

    _OMIT: ClassVar[tuple[str, ...]] = ("title", "date")

    ref: str
    title: str | None = None
    date: str | None = None
    attributed_to: list[str] = []
    score: float
    match: SearchMatch
    shares: list[str] = []


class Nearest(RefTitle):
    """The best of a create's weaker near matches: its ref and title, and ``score`` (0 to 1, how much its title
    says the same words) so the caller can judge how near it is."""

    score: float | None = None


class CreateResult(WriteResult):
    """What ``create`` returns: the new entity's ref (its id minted when none was given),
    its version, and the companions created beside it as refs. A create that repeats an
    existing entity, at any time, returns that entity with ``changed`` false, ``duplicate_of`` and a ``deduplicated:``
    warning. ``links``: the link fields it was written with and each one's targets, so an agent need not read it back
    to see its ``about`` landed. ``candidates``:
    for a kind that declares ``novelty``, the entities it most likely repeats (the same speaker, a title
    overlapping at least 0.6), at most five, best first. With none that close, ``near_matches`` counts the weaker
    ones and ``nearest`` is the best of them (ref and title). All three are absent when there is nothing, or when the create
    sent ``candidates=false``."""

    _OMIT: ClassVar[tuple[str, ...]] = ("body_sha256", "candidates", "duplicate_of", "nearest", "near_matches", "ref_as", "validate_only")

    #: Set when an identical entity already existed (ADR 0090): its ref, which is also ``ref``; nothing was written.
    duplicate_of: str | None = None
    #: In a batch, the ``ref_as`` name the item was given (``$name`` in the others), so a caller maps names to refs by name,
    #: not by position: the batch writes dependencies first, and its ids need not follow the items' order.
    ref_as: str | None = None
    emitted: list[str] = []
    #: The links the entity was written with, by link field: each target's ref, or the text of one still waiting.
    links: dict[str, list[str]] = {}
    candidates: list[Candidate] | None = None
    nearest: Nearest | None = None
    near_matches: int | None = None


class ItemRefusal(_Lean):
    """One batch item that was not written: the refusal a single ``create`` of it would have
    returned, without its ``details``. ``dependency_failed`` names the ``$name`` it needed."""

    _OMIT: ClassVar[tuple[str, ...]] = ("hint", "details", "ref_as")

    code: str
    message: str
    hint: str | None = None
    #: In a batch, the ``ref_as`` name of the item that was refused.
    ref_as: str | None = None
    #: What the single call's refusal carries (``current`` of a stale write, ``links`` of a blocked delete); an
    #: ``update`` or ``delete`` batch fills it, a ``create`` batch leaves it out (ADR 0061).
    details: dict[str, Any] | None = None


class CreateBatchResult(_Lean):
    """What ``create(items=…)`` returns: one entry per item, in the order sent — the item's
    :class:`CreateResult`, or its :class:`ItemRefusal`.

    ``warnings`` are those every written item earned (two or more were written), said once here and
    left out of each item's own (a2kay-rded): a cold index warns each observation the same way."""

    results: list[CreateResult | ItemRefusal]
    warnings: list[str] = []

    @classmethod
    def hoisting(cls, results: list[CreateResult | ItemRefusal]) -> CreateBatchResult:
        """The batch of ``results`` with the warnings every written item carries moved to the call."""
        written = [r for r in results if isinstance(r, CreateResult)]
        shared: list[str] = []
        if len(written) > 1:
            shared = [w for w in dict.fromkeys(written[0].warnings) if all(w in r.warnings for r in written)]
        if not shared:
            return cls(results=results)
        kept = [
            r.model_copy(update={"warnings": [w for w in r.warnings if w not in shared]}) if isinstance(r, CreateResult) else r
            for r in results
        ]
        return cls(results=kept, warnings=shared)


class ChangeBatchResult(_Lean):
    """What ``update(items=…)`` and ``delete(items=…)`` return: one entry per item, in the order sent: the
    item's :class:`WriteResult` or :class:`DeleteResult`, or its :class:`ItemRefusal`."""

    results: list[WriteResult | DeleteResult | ItemRefusal]


class FindBatchResult(BaseModel):
    """What ``find(queries=…)`` returns: one entry per question, in the order sent: the question's
    :class:`FindPage`, or its :class:`ItemRefusal`."""

    results: list[FindPage | ItemRefusal]


class ReadBatchResult(BaseModel):
    """What ``read(refs=…)`` returns: one entry per ref, in the order sent: the ref's
    :class:`EntityRead`, or its :class:`ItemRefusal`."""

    results: list[EntityRead | ItemRefusal]


class FeedbackResult(BaseModel):
    """Result of a ``feedback`` write — the persisted friction report (feedback-loop).

    ``id`` names the record; feedback is not a kind, so it is no ref."""

    id: str
    kind: str
    ts: str
    source_tool: str


class BaselineResult(BaseModel):
    """Outcome of `admin.baseline_validation` (two-gate-validation D-3): the
    ratchet baseline was (re)written with the vault's current block violations."""

    path: str
    nodes: int = 0
    checks: int = 0


class DeleteResult(BaseModel):
    """What ``delete`` returns; ``dangling_referrers`` are the children a forced delete left."""

    ref: str
    dangling_referrers: list[str] = []


class AttachmentResult(_Lean):
    """One attachment of ``ref``: its bytes, or with ``format="link"`` only its handle.

    ``(ref, name)`` is the durable handle: it stays valid for a later ``attachment`` call
    even when the bytes are too large to cross the wire.
    """

    _OMIT: ClassVar[tuple[str, ...]] = ("bytes", "text", "lines", "line_count", "projection")
    # Bytes travel as base64 in JSON: an attachment is binary as often as it is text. Pydantic's "base64" is the
    # URL-safe alphabet (`-`, `_`), so a plain decoder drops those characters and returns a shorter, broken file.
    model_config = ConfigDict(ser_json_bytes="base64", val_json_bytes="base64")

    ref: str
    name: str
    media_type: str | None = None
    size: int = 0
    # ``bytes`` shadows the builtin in the class namespace once it carries a
    # default, so annotate it through an alias to keep the type resolvable.
    bytes: _Bytes | None = None
    #: With ``format="text"``: the lines read, which lines they are (``"A-B"``), and how many
    #: the attachment has, so the next call asks for the line after ``B``.
    text: str | None = None
    lines: str | None = None
    line_count: int | None = None
    #: With ``format="text"`` on a binary: the projection file the text was read from.
    projection: str | None = None


class Attach(BaseModel):
    """A file to store; `role` is what it is (a conversation's `transcript`)."""

    model_config = ConfigDict(extra="forbid")

    local_file: str
    name: str | None = None
    media_type: str | None = None
    role: str = "supporting"


class BodyFile(BaseModel):
    # The body read from a local file (ADR 0058). No docstring on purpose: pydantic would send it
    # in create's and update's schemas both, and create's description says it once.

    model_config = ConfigDict(extra="forbid")

    local_file: str
    strip_front_matter: bool = False


class BodyEdit(BaseModel):
    # Replace `old_string` with `new_string` in the body: it must occur once, or set `replace_all`.
    # No docstring on purpose: update's description says it, and the schema would say it again.

    model_config = ConfigDict(extra="forbid")

    old_string: str
    new_string: str
    replace_all: bool = False


#: Said by every refusal of a malformed ``sensitive``: a bad value never saw the schema (a2kay-ba8o.3).
#: The levels are :data:`Sensitivity`; ``reason`` is shown to the owner when restricted asks.
SENSITIVE_SHAPE = '`sensitive` is {"level": "private" or "restricted", "reason": "why"}; reason is required'


class Sensitive(BaseModel):
    """Opt in; restricted asks the user."""

    model_config = ConfigDict(extra="forbid")

    level: Sensitivity
    #: Why: logged, and shown to the user when restricted asks them to approve.
    reason: str


class LocateResult(BaseModel):
    """Where an entity is stored — the operator's view, CLI only (``admin locate``)."""

    ref: str
    file: str
    attachments: str | None = None
    node: str


# --- graph ------------------------------------------------------------------


class WalkEdge(BaseModel):
    source_uri: str
    target_uri: str | None = None
    edge_type: str


class WalkResult(BaseModel):
    nodes: list[str] = []
    #: Each node's title by uri, so a reader can label what it drew without a read per node.
    titles: dict[str, str] = {}
    edges: list[WalkEdge] = []
    #: The walk met more entities than its `limit` and left the rest out.
    truncated: bool = False


class OverviewResult(WalkResult):
    """A `WalkResult` for the owner's graph, plus the day each entity happened, so a page can replay the vault in time."""

    #: Each node's day ("2026-07-03") by uri; an entity with no time of its own is left out.
    dates: dict[str, str] = {}


class ActivityResult(BaseModel):
    """The vault's shape for a dashboard: entities per kind, and per kind what happened per day (the last year) and per month."""

    kinds: dict[str, int] = {}
    days: dict[str, dict[str, int]] = {}
    months: dict[str, dict[str, int]] = {}


class KindPair(BaseModel):
    """References from one kind to another: how many point from ``source`` entities to ``target`` ones (inline items as their file)."""

    source: str
    target: str
    count: int


class KindLinksResult(BaseModel):
    """The vault's map for the owner: every pair of kinds that reference each other, with the number of references."""

    links: list[KindPair] = []
    #: Per kind, the entities with no link at all (kinds with none are left out).
    alone: dict[str, int] = {}


class BrokenRefRow(BaseModel):
    source_uri: str
    link_text: str | None = None
    #: `not_found` (nothing answers to the text) or `ambiguous` (several do: `candidates` names them).
    reason: str = "not_found"
    candidates: list[str] = []


class MentionClusterRow(BaseModel):
    """One `(source type, target type)` pair that recurs in prose but is not modelled.

    `coverage` is how much of the source type does it; `per_source` is how many
    targets each one names. Both are reported because a missing field is the
    combination — high coverage with `per_source` near 1 — and either alone
    describes ordinary prose just as well.
    """

    source_type: str
    target_type: str
    sources: int
    of_type: int
    coverage: float
    mentions: int
    per_source: float


class SchemaFindingRow(BaseModel):
    type: str
    check: str
    reason: str
    severity: str = "warn"


class ValidateVaultReport(BaseModel):
    broken_refs: list[BrokenRefRow] = []
    schema_findings: list[SchemaFindingRow] = []
    summary: dict[str, int] = {}
    #: The doctor's count of entities lacking each required field, by kind then field (``{observation: {derived_from: 9}}``):
    #: data that arrived before the field was required, which the next write to each one asks for.
    missing: dict[str, dict[str, int]] = {}
    #: The doctor's installed dists that differ from ``uv.lock`` (``name: installed X, uv.lock pins Y``): this
    #: environment runs other dependencies than the checkout was tested with. Reinstall with ``just install-owner``.
    dependency_mismatches: list[str] = []


# --- admin ------------------------------------------------------------------


class HistoryReport(BaseModel):
    """The vault's history, as the operator sees it (server-owned-history D18, D29).

    ``state`` is what the serve process last reported: ``ok``, ``pending`` (commits
    waiting for the push delay), ``offline``, ``auth``, ``conflict`` (the knowledge base is
    locked until ``conflicted`` are resolved), ``blocked`` (a local file is in the way of a
    merge), ``degraded``, ``no_remote``, ``off``, ``untracked``, or ``unknown`` when no server
    has reported.
    ``alerts`` are what a human must act on. Identity is not reported: the server supplies
    one per commit, so a missing git user never stops history.
    """

    tracked: bool = False
    remote: bool = False
    push_access: bool | None = None
    state: str = "unknown"
    alerts: list[str] = []
    unpushed: int = 0
    conflicted: list[str] = []
    last_error: str | None = None
    refused: list[str] = []
    checked_at: str | None = None
    synced_at: str | None = None


class PendingPaths(BaseModel):
    """What is in the vault but not yet in history, by why: ``tracked`` and ``untracked``
    wait for a commit (the watcher, the daily sweep); ``too_large`` and ``refused`` never
    enter history on their own."""

    tracked: list[str] = []
    untracked: list[str] = []
    too_large: list[str] = []
    refused: list[str] = []


class HistoryStatusResult(BaseModel):
    history: HistoryReport
    pending: PendingPaths


class AttachmentProblem(BaseModel):
    """One attachment whose bytes and manifest disagree (attachments-behind-a-blob-store D8).

    ``verdict``: ``missing`` (no bytes), ``mismatch`` (bytes whose SHA-256 differs from the
    recorded one, an unfetched LFS pointer included), ``unhashed`` (recorded before hashes
    were), ``binary_as_text`` (text-named bytes holding a NUL), ``unrecorded`` (a file in
    an attachment folder its manifest does not list).
    """

    entity: str
    name: str
    path: str
    verdict: str


class AttachmentVerifyReport(BaseModel):
    """What ``admin.verify_attachments`` found: problems only, with how many were ``ok``,
    the bytes held in git LFS (its storage only grows), and how many entries ``backfill``
    recorded a hash for."""

    ok: int = 0
    problems: list[AttachmentProblem] = []
    lfs_bytes: int = 0
    backfilled: int = 0


class DuplicateReport(BaseModel):
    """What ``check_duplicates`` did (ADR 0090): each exact copy dropped as ``dropped -> kept`` (its links moved to the one
    that stays), each ask filed for entities that share a name but differ, and each copy it could not collapse."""

    collapsed: list[str] = []
    asked: list[str] = []
    refused: list[str] = []


class HistorySyncResult(BaseModel):
    """What one sync did (server-owned-history D11, D12).

    ``state`` is the history state after it; ``merge`` what the merge did (``up_to_date``,
    ``fast_forward``, ``merged``, ``conflict``, ``blocked``, or None when it never got that
    far); ``pushed`` whether the remote now has every local commit; ``conflicted`` the files
    still holding conflict markers; ``hint`` what to do next.
    """

    state: str
    merge: str | None = None
    pushed: bool = False
    conflicted: list[str] = []
    last_error: str | None = None
    hint: str | None = None


class HealthResult(BaseModel):
    vault_writable: bool
    dot_a2kay_present: bool
    graph_db_present: bool
    config_readable: bool
    types_registered: int
    history: HistoryReport = HistoryReport()
    vault_format: int | None = None  # the format the vault records (ADR 0051); None: it records none
    code_format: int = 0  # the one format this a2kay reads


class InstanceInfo(BaseModel):
    instance: str
    vault_root: str
    derived_root: str
    node_count: int
    types: list[str] = []


class ReindexResult(BaseModel):
    nodes_before: int
    nodes_after: int
    nodes_upserted: int
    edges_upserted: int
    pending_edges: int


class ReconcileResult(BaseModel):
    created: list[str] = []
    modified: list[str] = []
    deleted: list[str] = []
    orphan: list[str] = []
    summary: dict[str, int] = {}


class ProfileResult(BaseModel):
    frontmatter: dict[str, Any]  # arbitrary profile YAML — A2K-NO-DICT-STR-ANY disabled by design
    body: str


class ProfileSetResult(BaseModel):
    path: str
    written: bool


class ExportResult(BaseModel):
    dest: str
    files_copied: int


class ResyncNamesResult(BaseModel):
    links_updated: int
    files_changed: int
    #: Markdown with stale link names that no kind places — left alone, because there is
    #: no store to write it through (ADR 0037).
    skipped_non_entity: int = 0


# --- jobs (admin.* job verbs) -----------------------------------------------


class JobSummary(BaseModel):
    name: str
    valid: bool
    reason: str | None = None
    schedule: str | None = None
    triggers: list[str] = []
    needs: list[str] = []
    #: Kinds the job declares that this vault does not register; the job will not run
    #: until they are (ADR 0037).
    missing_kinds: list[str] = []
    llm_model: str | None = None
    llm_provider: str | None = None
    timeout_seconds: int = 300


class JobRunReport(BaseModel):
    name: str
    status: str  # success | failed | timed-out
    duration_ms: int
    result: Any = None
    error: str | None = None


class JobStatusReport(BaseModel):
    name: str
    found: bool
    status: str | None = None
    duration_ms: int | None = None
    result: Any = None
    error: str | None = None


class TrustResult(BaseModel):
    vault: str
    trusted: bool


class SearchHit(_Lean):
    """One entity a spoke or CLI ``search`` found (ADR 0023, mcp-wire-v2 D16).

    Named by ``ref``. ``score`` is the fused rank the evidence job reads; agents never see
    it (their search is ``find(text=…)``). ``match`` is unset for ``mode="lex"``.
    """

    _OMIT: ClassVar[tuple[str, ...]] = ("title", "match", "hits")

    ref: str
    type: str
    title: str | None = None
    snippet: str
    score: float
    #: Which kind of match this is: the query IS its name (ref, id, title, alias), every
    #: word and exact term occurs in it (`text`), or it is only similar (`related`).
    match: SearchMatch | None = None
    #: Matching passages in this entity (text tier).
    hits: int | None = None


class SearchPage(Page[SearchHit]):
    """One hit per entity, best first. ``total`` counts the name and text matches,
    however many ``limit`` kept; the related tail is never counted."""

    total: int | None = None


# --- discovery (meta.intro) -------------------------------------------------


class CopilotSection(BaseModel):
    """Hand-authored KB conventions from `.a2kay/prompt.md`."""

    text: str | None = None


class UserSection(_Lean):
    """Owner context from the authored profile or an unambiguous self-tagged person."""

    # `status` says which answer this is (06-orientation §4.1): `ok` from the kernel;
    # `fallback` when there is none but a person carries the `self` tag — then only that
    # person's `ref` and title, never its fields or body; `missing` when there is
    # neither. `fix` is present exactly when `status` is not `ok`.
    _OMIT: ClassVar[tuple[str, ...]] = (
        "text",
        "ref",
        "name",
        "aliases",
        "person",
        "fix",
        "guide",
        "standing_docs",
        "standing_docs_total",
        "complete",
    )

    text: str | None = None
    #: How big the profile body should be, sent with an authored profile (a2kay-ba8o.19).
    guide: str | None = None
    #: The owner's working docs the profile links, a bounded list; ``complete`` is false and
    #: ``standing_docs_total`` says how many exist when it is cut (a2kay-ba8o.20).
    standing_docs: list[RefTitle] | None = None
    standing_docs_total: int | None = None
    complete: bool | None = None
    status: Literal["ok", "fallback", "missing"] = "missing"
    ref: str | None = None
    name: str | None = None
    aliases: list[str] | None = None
    person: RefTitle | None = None
    fix: str | None = None


class RecentEntity(BaseModel):
    type: str
    id: str
    title: str | None = None
    path: str | None = None
    # The graph's `updated` stamp the list is ordered by (newest first).
    updated: str | None = None


class Route(BaseModel):
    """An everyday question of a kind and the one call that answers it, spelled for the caller's surface (ADR 0068)."""

    ask: str
    call: str


class GroupLine(_Lean):
    """One group of kinds on the first screen: its word, what it is for, and the kinds' names (space-separated, no more)."""

    _OMIT: ClassVar[tuple[str, ...]] = ("about",)

    group: str
    about: str | None = None
    kinds: str


class SkillLine(BaseModel):
    name: str
    description: str | None = None


class SkillsSection(BaseModel):
    skills: list[SkillLine] = []
    total: int = 0


class TypeStructure(BaseModel):
    """A type's write-time shape — L1 only (lean-l0-ontology D1)."""

    # Effective file shape ("leaf" | "container"), so an agent learns which types are
    # per-node folders.
    shape: str = "container"
    # The kinds that may live under this one (named by their own ``parents``).
    composition: list[str] = []


class InlineCount(BaseModel):
    # How many inline items one field of a kind holds, across the vault.
    field: str
    kind: str
    count: int


class TypeLine(_Lean):
    """One routing line per registered kind — the intro menu.

    L0 answers the question a cold agent has at connect time — *which kind do I reach
    for* — with its name, its ``when_to_use`` trigger and its count. The write-time
    structure is L1-only (``detail=True``); one kind's fields are ``intro(kinds=[…])``.
    """

    _OMIT: ClassVar[tuple[str, ...]] = ("structure", "items")

    name: str
    # One-line trigger describing when to reach for this type (lean-ontology D-4).
    when_to_use: str = ""
    # L1-only write-time structure, nested under ONE optional member.
    structure: TypeStructure | None = None
    # Entities of this kind in the vault (06-orientation §4.3): the menu and the
    # counts are one enumeration, so they cannot disagree.
    count: int = 0
    # The inline items this kind's entities carry (a person's rows of an inline kind): never a
    # row of their own. Left out when there are none.
    items: list[InlineCount] | None = None


class TypeCount(BaseModel):
    type: str
    count: int


class ModelBudgetSummary(BaseModel):
    """UTC-day model attempts, not an estimate of token usage or currency cost."""

    day: str
    jobs: int
    attempts: int
    exhausted: int


class StatsSection(BaseModel):
    """The graph's size, its waiting links, and markdown ``find`` cannot reach."""

    nodes_total: int = 0
    #: Items inside an entity (for example a person's employment rows) that ``find`` lists as rows of their
    #: own kind; not in ``nodes_total``, so the two totals reconcile (mcp-feedback r3 §3).
    inline_items: int | None = None
    broken_refs: int = 0
    unindexed_files: int = 0
    #: How many entities are private and restricted, left out of every other number here
    #: (entity-sensitivity); absent when there are none.
    sensitive: dict[str, int] | None = None
    model_budget: ModelBudgetSummary | None = None

    @model_serializer(mode="wrap")
    def _drop_absent(self, handler: SerializerFunctionWrapHandler):
        return _drop_none(handler(self), ("sensitive", "inline_items", "model_budget"))


class KindField(_Lean):
    """One field of a kind as ``intro(kinds=[…])`` shows it.

    A link field's ``type`` spells the kinds it accepts; an inline kind shows as a field whose
    ``fields`` are the inline kind's own.
    """

    _OMIT: ClassVar[tuple[str, ...]] = (
        "required_when",
        "list",
        "set",
        "default",
        "enum",
        "classes",
        "one_of",
        "max_length",
        "inherited_from",
        "fields",
    )

    name: str
    type: str
    required: bool = Field(default=False, exclude_if=lambda value: value is False)
    #: When the field is required though ``required`` is false: the kind's conditions that name it
    #: (``status is refused``).
    required_when: builtins.list[str] | None = None
    # True for a list field; left out otherwise. Named as the wire names it, so the members
    # below spell the builtin `builtins.list`.
    list: bool | None = None
    # True for a `set[…]`: `update` changes its members with add/remove, or swaps it whole with `replace`.
    set: bool | None = None
    default: str | int | bool | None = None
    enum: builtins.list[str] | None = None
    classes: dict[str, builtins.list[str]] | None = None
    # The field (a list of the same kind) whose values this one must be among.
    one_of: str | None = None
    # The most characters the value may hold; a longer one is refused as `too_long`.
    max_length: int | None = None
    # Where a field the kind does not declare itself comes from (``base``).
    inherited_from: str | None = None
    fields: builtins.list[KindField] | None = None


class KindLink(_Lean):
    """A kind this one sits under, or one it holds, with when to reach for it."""

    _OMIT: ClassVar[tuple[str, ...]] = ("when_to_use",)

    kind: str
    when_to_use: str | None = None


class KindAspect(_Lean):
    """An aspect that may attach to a kind: a plugin's fields on its entities, named with the plugin's prefix.

    Writing any of ``fields`` attaches the aspect and clearing the last detaches it (ADR 0042 item 11).
    """

    _OMIT: ClassVar[tuple[str, ...]] = ("guidance",)

    name: str
    fields: builtins.list[KindField] = []
    guidance: str | None = None


class KindBody(_Lean):
    """What a kind's body is for (ADR 0052): ``policy`` expected|none|optional|derived, and the
    states in which an ``expected`` body may stay empty (``status: refused with refused_because``)."""

    _OMIT: ClassVar[tuple[str, ...]] = ("empty_when",)

    policy: str
    empty_when: builtins.list[str] | None = None


class KindFilter(_Lean):
    """An actual query predicate: space-separated operators, enum values and applicable classes."""

    _OMIT: ClassVar[tuple[str, ...]] = ("enum", "classes", "class_operators")
    name: str
    type: str
    enum: list[str] | None = None
    classes: dict[str, list[str]] | None = None
    #: Operators for ordinary values; class operators apply only to @class values.
    operators: str = "= !="
    class_operators: str | None = None


class KindStructure(_Lean):
    """One kind's whole contract: what ``intro(kinds=[…])`` returns, every rule a write of it applies
    (ADR 0052). ``aspects`` are the ones that may attach to it; ``constitution`` the vault's rule
    sections whose heading is a field of the kind."""

    _OMIT: ClassVar[tuple[str, ...]] = (
        "guidance",
        "id",
        "handle",
        "placement",
        "body",
        "rules",
        "must",
        "unique",
        "attach",
        "time",
        "summary",
        "parents",
        "children",
        "inline_in",
        "aspects",
        "constitution",
        "routes",
        "shared_fields",
        "filters",
        "relationships",
        "shared_filters",
        "shared_relationships",
    )

    kind: str
    when_to_use: str = ""
    #: How an entity of the kind is usually written: its body sections, what to link.
    guidance: str | None = None
    #: What an id is and how one is minted when a create names none (``instant: …``).
    id: str | None = None
    #: How the kind is numbered under its parent (``ADR {n:04}``): write ``[[ADR 0007]]`` inside a project.
    handle: str | None = None
    #: Where its file goes; ``{parent_path}`` means a create needs a ``parent``.
    placement: str | None = None
    body: KindBody | None = None
    #: What holds while a field has a value, beyond a required field (a body section, a value refused).
    rules: list[str] | None = None
    #: What a write needs across fields, one line per rule: ``exactly one of a, b``, ``at least one of …``, ``at most one of …``.
    must: list[str] | None = None
    #: Fields no two entities of the kind may share a value of.
    unique: list[str] | None = None
    #: How a file is attached on create or update.
    attach: str | None = None
    time: list[str] | None = None
    summary: list[str] | None = None
    fields: list[KindField] = Field(default_factory=list, exclude_if=lambda value: not value)
    filters: list[KindFilter] | None = None
    relationships: list[KindFilter] | None = None
    #: Indexes into the response's shared field definitions; only these apply to this kind.
    #: Indexes into IntroResult.shared_queries; these predicates apply to this kind.
    shared_filters: list[int] | None = None
    shared_relationships: list[int] | None = None
    shared_fields: list[int] | None = None
    parents: list[KindLink] | None = None
    children: list[KindLink] | None = None
    inline_in: list[str] | None = None
    aspects: list[KindAspect] | None = None
    constitution: str | None = None
    #: The calls that answer this kind's everyday questions, spelled for the caller's surface (ADR 0068).
    routes: list[Route] | None = None


class AskLine(BaseModel):
    """One open ask: a question from the system waiting for the owner's answer (asks)."""

    id: str
    question: str
    about: list[str] = []
    asked_by: str | None = None


class AsksSection(BaseModel):
    """Pending-question count at overview; explicit asks view lists a bounded complete page.

    Answer with an update; the asker applies the answer and deletes the ask.
    """

    asks: list[AskLine] = []
    shown: int = 0
    total: int = 0

    @model_serializer(mode="wrap")
    def _drop_unlisted(self, handler: SerializerFunctionWrapHandler):
        """At L0 no ask is listed: `asks: []` and `shown: 0` say nothing, so only `total` is sent (ADR 0068)."""
        data = handler(self)
        if isinstance(data, dict) and not self.asks:
            data.pop("asks", None)
            data.pop("shown", None)
        return data


class ConstitutionSection(BaseModel):
    """The `global` rules `intro` sends (ingestion-constitution): the plugins' brief, then the vault's own (ADR 0056).

    The scoped rules are the write-time slice of `intro(kinds=[…])`; a2kay sends none of its own (ADR 0068).
    """

    #: The installed plugins' rules (the kernel's brief), shipped with a2kay and always current.
    plugin_rules: str | None = None
    #: The vault's own rules (``.a2kay/constitution.md``), the owner's, read last.
    vault_rules: str | None = None

    @model_serializer(mode="wrap")
    def _drop_absent(self, handler: SerializerFunctionWrapHandler):
        return _drop_none(handler(self), ("plugin_rules", "vault_rules"))


class ProfileBacklink(BaseModel):
    """An entity that links to the profile kernel — identity projection (ADR 0037)."""

    type: str
    id: str
    title: str | None = None


class ProfileStaleness(BaseModel):
    """Whether activity has outrun the hand-edited kernel."""

    entities_touched_since_kernel: int = 0
    kernel_is_stale: bool = False


class ProfileSuggestResult(BaseModel):
    """The non-mutating proposal packet returned by `meta.suggest_profile` (ADR 0037).

    Deterministic assembly: the current kernel body (full, untruncated) plus the
    identity signals an agent needs to draft a kernel edit. The agent drafts the
    prose, shows the user, and applies it with an `update`; this verb mutates
    nothing.
    """

    has_kernel: bool
    current_kernel: str | None = None
    identity_backlinks: list[ProfileBacklink] = []
    backlinks_total: int = 0
    recent: list[RecentEntity] = []
    type_counts: list[TypeCount] = []
    staleness: ProfileStaleness = ProfileStaleness()
    guidance: str = ""


class DiscoveryCall(BaseModel):
    """An exact supported next call, rendered from one typed machine contract."""

    tool: Literal["intro"] = "intro"
    args: dict[str, str | list[str]]


class CatalogCard(_Lean):
    """One navigation choice, never evidence of stored personal data."""

    _OMIT: ClassVar[tuple[str, ...]] = ("applies_to",)
    name: str
    category: Literal["plugin", "group", "kind", "aspect"]
    about: str
    applies_to: list[str] | None = None
    next: DiscoveryCall

    @property
    def key(self) -> str:
        return f"{self.name}:{self.category}"


class CatalogPage(_Lean):
    """A bounded branch with a revision-bound continuation."""

    _OMIT: ClassVar[tuple[str, ...]] = ("plugin", "group", "guidance", "next", "next_cursor")
    revision: str
    plugin: str | None = None
    group: str | None = None
    guidance: str | None = None
    items: list[CatalogCard]
    total: int
    next_cursor: str | None = None
    next: DiscoveryCall | None = None


class IntroResult(_Lean):
    """A bounded catalog page, one explicit view, or kind contracts (ADR 0068).

    In a batch, each kind's shared-field indexes refer to this result's field definitions.
    A continuation is an exact typed call; it never implicitly expands unrelated views.
    """

    _OMIT: ClassVar[tuple[str, ...]] = (
        "copilot",
        "user",
        "groups",
        "find_first",
        "constitution",
        "next",
        "skills",
        "ontology",
        "stats",
        "asks",
        "kinds",
        "build",
        "catalog",
        "shared_fields",
        "shared_queries",
        "revision",
        "next_call",
        "purpose",
        "plugin_guidance",
        "global_rules",
        "complete",
        "health",
    )

    catalog: CatalogPage | None = None
    #: Set only while the knowledge base is locked by a merge conflict: why, which files, and the way out (a2kay-ba8o.39).
    health: str | None = None
    purpose: Literal["read", "write", "both"] | None = None
    plugin_guidance: list[str] | None = None
    global_rules: str | None = None
    complete: bool | None = None
    shared_fields: list[KindField] | None = None
    #: Shared query definitions, referenced by cards' shared_filters/shared_relationships indexes.
    shared_queries: list[KindFilter] | None = None
    revision: str | None = None
    next_call: DiscoveryCall | None = None
    copilot: CopilotSection | None = None
    #: The code this server runs (``version+count.gsha``): a tool list older than the repo shows here (a2kay-p0h0.1).
    build: str | None = None
    user: UserSection | None = None
    #: The kinds by group, names only: choosing one is ``intro(kinds=[…])``'s to explain.
    groups: list[GroupLine] | None = None
    #: How to reach the parent a write files under: ``find`` it, never guess its ref.
    find_first: str | None = None
    constitution: ConstitutionSection | None = None
    #: What to do before a first create.
    next: str | None = None
    skills: SkillsSection | None = None
    ontology: list[TypeLine] | None = None
    stats: StatsSection | None = None
    asks: AsksSection | None = None
    #: Several kinds' structures, in the order ``intro(kinds=[…])`` named them.
    kinds: list[KindStructure] = Field(default_factory=list, exclude_if=lambda value: not value)


__all__ = [
    "AskLine",
    "AsksSection",
    "Attach",
    "AttachmentInfo",
    "AttachmentProblem",
    "AttachmentResult",
    "AttachmentVerifyReport",
    "BaselineResult",
    "BodyEdit",
    "BodyFile",
    "BodySize",
    "BrokenRefRow",
    "Candidate",
    "CatalogCard",
    "CatalogPage",
    "ChangeBatchResult",
    "CheckEntry",
    "ConstitutionSection",
    "ConstitutionSetResult",
    "CopilotSection",
    "CreateBatchResult",
    "CreateResult",
    "DeleteResult",
    "DeletedType",
    "DiscoveryCall",
    "EdgeRow",
    "EntityMeta",
    "EntityRead",
    "EntityRow",
    "ExportResult",
    "FacetValue",
    "Facets",
    "FeedbackResult",
    "FindBatchResult",
    "FindPage",
    "GroupLine",
    "HealthResult",
    "HistoryReport",
    "HistoryStatusResult",
    "HistorySyncResult",
    "InlineCount",
    "InstanceInfo",
    "IntroResult",
    "ItemRefusal",
    "JobRunReport",
    "JobStatusReport",
    "JobSummary",
    "KindField",
    "KindFilter",
    "KindLink",
    "KindStructure",
    "LinkRead",
    "LinkRow",
    "LocateResult",
    "MentionClusterRow",
    "OutlineEntry",
    "PendingPaths",
    "ProfileBacklink",
    "ProfileResult",
    "ProfileSetResult",
    "ProfileStaleness",
    "ProfileSuggestResult",
    "ProjectionInfo",
    "ReadBatchResult",
    "RecentEntity",
    "ReconcileResult",
    "RefTitle",
    "ReindexResult",
    "ResyncNamesResult",
    "Route",
    "SchemaFindingRow",
    "SearchHit",
    "SearchMatch",
    "SearchMode",
    "SearchPage",
    "SkillLine",
    "SkillsSection",
    "StatsSection",
    "TrustResult",
    "TypeCount",
    "TypeDescription",
    "TypeLine",
    "TypeStructure",
    "TypeSummary",
    "TypeValidation",
    "UnresolvedMention",
    "UserSection",
    "ValidateVaultReport",
    "WalkEdge",
    "WalkResult",
    "WriteResult",
]
