"""One kind's contract as ``intro(kinds=[...])`` shows it: fields, filters, links, aspects, routes."""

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
    states in which an ``expected`` body may stay empty (``status: refused with refused_because``)."""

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
    #: Operators for ordinary values; class operators apply only to @class values.
    operators: str = "= !="
    class_operators: str | None = None


class KindStructure(Lean, BaseModel):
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
