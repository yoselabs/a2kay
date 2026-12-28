from __future__ import annotations

from typing import TYPE_CHECKING, cast

from a2kay.core.schema import FieldSpec
from a2kay.core.schema.field_types import parse as parse_field_type

if TYPE_CHECKING:
    from collections.abc import Mapping

LIST_KIND = "list"
ITEM_KIND = "list_item"


def item_field_declarations(list_fields: Mapping[str, object]) -> list[dict[str, object]]:
    raw = list_fields.get("item_fields")
    declared: list[object] = list(raw) if isinstance(raw, list) else []
    kept = [cast("dict[str, object]", d) for d in declared if isinstance(d, dict) and isinstance(d.get("name"), str) and d["name"]]
    return [{**d, "type": d["type"] if isinstance(d.get("type"), str) else "string"} for d in kept]


def item_field_specs(list_fields: Mapping[str, object]) -> tuple[FieldSpec, ...]:
    specs: list[FieldSpec] = []
    for declared in item_field_declarations(list_fields):
        name, type_ = str(declared["name"]), str(declared["type"])
        if parse_field_type(type_) is None:
            continue
        enum = cast("list[object] | None", declared.get("enum"))
        specs.append(
            FieldSpec(
                name=name,
                type=type_,
                required=declared.get("required") is True,
                enum=tuple(str(v) for v in enum) if isinstance(enum, list) and enum else None,
            )
        )
    return tuple(specs)
