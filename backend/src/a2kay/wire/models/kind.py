from __future__ import annotations

import builtins
from typing import ClassVar

from pydantic import BaseModel, Field

from a2kay.wire.models.lean import Lean


class Route(BaseModel):
    """An everyday question of a kind and the one call that answers it, spelled for the caller's surface (ADR 0068)."""

    ask: str
    call: str


class KindField(Lean, BaseModel):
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
    required_when: builtins.list[str] | None = None
    list: bool | None = None
    set: bool | None = None
    default: str | int | bool | None = None
    enum: builtins.list[str] | None = None
    classes: dict[str, builtins.list[str]] | None = None
    one_of: str | None = None
    max_length: int | None = None
    inherited_from: str | None = None
    fields: builtins.list[KindField] | None = None


class KindLink(Lean, BaseModel):
    """A kind this one sits under, or one it holds, with when to reach for it."""

    _OMIT: ClassVar[tuple[str, ...]] = ("when_to_use",)

    kind: str
    when_to_use: str | None = None


class KindAspect(Lean, BaseModel):
    """An aspect that may attach to a kind: a plugin's fields on its entities, named with the plugin's prefix.

    Writing any of ``fields`` attaches the aspect and clearing the last detaches it (ADR 0042 item 11).
    """

    _OMIT: ClassVar[tuple[str, ...]] = ("guidance",)

    name: str
    fields: builtins.list[KindField] = []
    guidance: str | None = None


class KindBody(Lean, BaseModel):
    """What a kind's body is for (ADR 0052): ``policy`` expected|none|optional|derived, and the
    states in which an ``expected`` body may stay empty (``status: refused with refused_because``).
    """

    _OMIT: ClassVar[tuple[str, ...]] = ("empty_when",)

    policy: str
    empty_when: builtins.list[str] | None = None


class KindFilter(Lean, BaseModel):
    """An actual query predicate: space-separated operators, enum values and applicable classes."""

    _OMIT: ClassVar[tuple[str, ...]] = ("enum", "classes", "class_operators")
    name: str
    type: str
    enum: list[str] | None = None
    classes: dict[str, list[str]] | None = None
    operators: str = "= !="
    class_operators: str | None = None


class KindStructure(Lean, BaseModel):
    """One kind's whole contract: what ``intro(kinds=[…])`` returns, every rule a write of it applies
    (ADR 0052). ``aspects`` are the ones that may attach to it; ``constitution`` the vault's rule
    sections whose heading is a field of the kind.
    """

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
    guidance: str | None = None
    id: str | None = None
    handle: str | None = None
    placement: str | None = None
    body: KindBody | None = None
    rules: list[str] | None = None
    must: list[str] | None = None
    unique: list[str] | None = None
    attach: str | None = None
    time: list[str] | None = None
    summary: list[str] | None = None
    fields: list[KindField] = Field(default_factory=list, exclude_if=lambda value: not value)
    filters: list[KindFilter] | None = None
    relationships: list[KindFilter] | None = None
    shared_filters: list[int] | None = None
    shared_relationships: list[int] | None = None
    shared_fields: list[int] | None = None
    parents: list[KindLink] | None = None
    children: list[KindLink] | None = None
    inline_in: list[str] | None = None
    aspects: list[KindAspect] | None = None
    constitution: str | None = None
    routes: list[Route] | None = None
