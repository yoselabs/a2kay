"""The ontology verbs' returns: what a kind is, as the owner UI and ``ontology.describe`` show it."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from a2kay.wire.models.kind import KindField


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
    ui: dict[str, object] | None = None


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
    conditions: list[dict[str, object]] = []
    cardinality_per_instance: int | None = None
    validation_overrides: dict[str, str] = {}
    # One-line trigger describing when to reach for this type (lean-ontology D-4).
    when_to_use: str = ""
    # How an entity of this kind is usually written (kinds-without-templates).
    guidance: str = ""
    # What the body is for, as authored (expected|none|optional); when it may stay empty is a condition's `body: optional`.
    body: str | None = None
    #: Hints for the owner UI as authored (ADR 0082); absent: none.
    ui: dict[str, object] | None = None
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
