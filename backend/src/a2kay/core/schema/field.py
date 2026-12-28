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
    type: str = "string"
    required: bool = False
    enum: tuple[str, ...] | None = None
    one_of: str | None = None
    max_length: int | None = None
    classes: dict[str, tuple[str, ...]] | None = None
    default: str | int | bool | None = None
    sensitivity: Level | None = None
    fields: tuple[FieldSpec, ...] | None = None
    hint: str | None = None
    standalone: bool | None = None
    ui: FieldUi | None = None
    person_names: bool | None = None
    retired: str | None = None
    item_key: str | None = Field(default=None, exclude=True)
    inherited: bool = Field(default=False, exclude=True)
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
        parsed = self._parsed
        return parsed is not None and parsed.is_set

    @property
    def link_target(self) -> str | None:
        parsed = self._parsed
        return parsed.link_target if parsed is not None else None

    @property
    def link_kinds(self) -> frozenset[str] | None:
        target = self.link_target
        if target is None or target == "any":
            return None
        return frozenset(target.split("|"))

    @property
    def node_kind(self) -> str | None:
        parsed = self._parsed
        return parsed.node_kind if parsed is not None else None

    @property
    def enum_order(self) -> tuple[str, ...] | None:
        parsed = self._parsed
        return parsed.enum_order if parsed is not None else None

    @property
    def allowed_values(self) -> tuple[str, ...] | None:
        return self.enum_order or self.enum

    @model_serializer(mode="wrap")
    def _written(self, handler: SerializerFunctionWrapHandler) -> dict[str, object]:
        dumped: dict[str, object] = handler(self)
        if self.node_kind is not None:
            dumped.pop("fields", None)
        kept = prune_dict(dumped)
        kept["type"], kept["required"] = dumped["type"], dumped["required"]
        return kept
