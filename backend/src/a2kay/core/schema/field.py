"""``FieldSpec``: one declared frontmatter field of a kind."""

from __future__ import annotations

from typing import TYPE_CHECKING

from lean_wire import prune_dict
from pydantic import BaseModel, Field, SerializerFunctionWrapHandler, model_serializer

from a2kay.core.schema.field_types import parse as parse_field_type
from a2kay.core.sensitivity import Level

if TYPE_CHECKING:
    from a2kay.core.schema.field_types import FieldType

from a2kay.core.schema.base import Spec
from a2kay.core.schema.ui import FieldUi


class FieldSpec(Spec, BaseModel):
    """Declared frontmatter field on a type.

    ``type`` and ``required`` are written even at their defaults: a field
    declaration a human reads should say what it accepts without the reader
    having to know what this module's defaults are.

    ``type`` is kept as authored; what it means (a link, an inline kind, an ordered
    enum) is read through the properties below, parsed by :mod:`a2kay.core.schema.field_types`.
    """

    name: str
    type: str = "string"  # see a2kay.core.schema.field_types for the grammar
    required: bool = False
    # Optional value constraint (Change 2): allowed values, compiled to a JSON
    # Schema ``enum``. Absent (``None``) means unconstrained by value.
    enum: tuple[str, ...] | None = None
    # A value constraint read from the entity itself: the name of a ``list[string]``
    # field of the same kind whose values this one must be among (an ask's ``answer``
    # is one of its ``options``). An empty or absent list leaves the value free.
    one_of: str | None = None
    # The most characters a ``string`` value may hold (compiled to JSON Schema ``maxLength``); a longer one is
    # refused as ``too_long`` naming the limit. Absent means no limit.
    max_length: int | None = None
    # Lifecycle classes over the enum's values (mcp-wire-v2 D17): class name → values.
    # `find(where={"status": "@open"})` matches a class; `intro`'s map counts `live`.
    classes: dict[str, tuple[str, ...]] | None = None
    # What the graph records for an entity that leaves the field out (ADR 0038). Never
    # written into the entity's file.
    default: str | int | bool | None = None
    # A value a read withholds unless the call may see this level (entity-sensitivity): the
    # entity stays findable, only this field is left out.
    sensitivity: Level | None = None
    # Nested sub-fields: authored for ``object`` / ``list[object]``; for
    # ``list[<inline kind>]`` filled in memory from the inline kind when the ontology
    # loads, and never written back. ``None`` for every flat type.
    fields: tuple[FieldSpec, ...] | None = None
    # What a refusal of a missing required value tells the writer to do (ADR 0055): the teaching half
    # of ``required_field``, written by the kind's author. Never shown in a kind's contract.
    hint: str | None = None
    # The value must read on its own, away from where it was written (ADR 0055): a pronoun or a
    # relative date in it (``they``, ``next week``) earns an ``unresolved_deictic`` finding (ADR 0072).
    standalone: bool | None = None
    # What the owner UI may be told about the field: a unit the type cannot say (ADR 0082).
    ui: FieldUi | None = None
    # The strings are names of persons (a conversation's ``participants``): a first name that more than one person
    # answers to is an ``ambiguous_name`` (ADR 0076), so the writer gives the full name.
    person_names: bool | None = None
    # The field is retired: still read, refused on write, and this says what a writer does instead (ADR 0075).
    retired: str | None = None
    # The inline kind's ``key`` (ADR 0038): the item field that titles each item and,
    # without an ``id``, gives it its identity. In memory only, set with ``fields``.
    item_key: str | None = Field(default=None, exclude=True)
    # Inherited from the core ``base`` definition rather than declared by the kind. In
    # memory only: the kind's file never carries it.
    inherited: bool = Field(default=False, exclude=True)
    # The aspects (``plugin.aspect``) that declare this field of the kind, when it is one a
    # plugin's aspect adds (ADR 0042 item 11). In memory only: the kind's file never carries it.
    aspects: tuple[str, ...] = Field(default=(), exclude=True)

    @property
    def _parsed(self) -> FieldType | None:
        return parse_field_type(self.type)

    @property
    def is_list(self) -> bool:
        parsed = self._parsed
        return parsed is not None and parsed.is_list

    @property
    def is_set(self) -> bool:
        """Whether the field is a ``set[…]``: changed by ``add``/``remove``, never resent whole."""
        parsed = self._parsed
        return parsed is not None and parsed.is_set

    @property
    def link_target(self) -> str | None:
        """The kinds a link field points at as written (``org|person``, ``any``), else ``None``."""
        parsed = self._parsed
        return parsed.link_target if parsed is not None else None

    @property
    def link_kinds(self) -> frozenset[str] | None:
        """The kinds a link may reach; ``None`` for ``any`` and for a field that is not a link."""
        target = self.link_target
        if target is None or target == "any":
            return None
        return frozenset(target.split("|"))

    @property
    def node_kind(self) -> str | None:
        """The inline kind each item of a ``list[<inline kind>]`` field is, else ``None``."""
        parsed = self._parsed
        return parsed.node_kind if parsed is not None else None

    @property
    def enum_order(self) -> tuple[str, ...] | None:
        """An ordered enum's values, weakest first, else ``None``."""
        parsed = self._parsed
        return parsed.enum_order if parsed is not None else None

    @property
    def allowed_values(self) -> tuple[str, ...] | None:
        """The values the field accepts, from ``enum[a < b]`` or ``enum:``; ``None`` if any."""
        return self.enum_order or self.enum

    @model_serializer(mode="wrap")
    def _written(self, handler: SerializerFunctionWrapHandler) -> dict[str, object]:
        dumped: dict[str, object] = handler(self)
        if self.node_kind is not None:
            dumped.pop("fields", None)  # the inline kind's, filled in at load
        kept = prune_dict(dumped)
        kept["type"], kept["required"] = dumped["type"], dumped["required"]
        return kept
