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
    type: str
    many: bool = False
    link_to: list[str] | None = None
    enum: list[str] | None = None
    classes: dict[str, list[str]] | None = None
    required: bool = False
    format: str | None = None


class UiIncoming(BaseModel):
    """A field of another kind that links to this kind: ``conversation.people`` for a person."""

    kind: str
    field: str


class UiKind(BaseModel):
    """One kind as the web UI needs it: what it holds, how it is timed and summarized, and who links to it."""

    name: str
    storage: Literal["file", "inline"] = "file"
    group: str = ""
    shape: Literal["leaf", "container"]
    parents: list[str] = Field(default_factory=list)
    children: list[str] = Field(default_factory=list)
    time: list[str] = Field(default_factory=list)
    summary: list[str] = Field(default_factory=list)
    fields: list[UiField] = Field(default_factory=list)
    incoming: list[UiIncoming] = Field(default_factory=list)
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
    root_pattern: str | None = None
    shape: str
    fields: list[KindField] = []
    time: list[str] = []
    summary: list[str] = []
    unique: list[str] = []
    parents: list[str] = []
    children: list[str] = []
    on_create_emit: list[str] = []
    conditions: list[dict[str, object]] = []
    cardinality_per_instance: int | None = None
    validation_overrides: dict[str, str] = {}
    when_to_use: str = ""
    guidance: str = ""
    body: str | None = None
    ui: dict[str, object] | None = None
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
