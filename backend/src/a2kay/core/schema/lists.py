"""Lists: the shape for groceries, bicycles, a toy box (ADR 0042 item 12).

A ``list`` declares, in its ``item_fields``, the fields each of its ``list_item`` entities may
carry beyond the kind's own. The declaration is data on the list entity, not a kind: a new
purpose is a new list. An item is checked against its list's declaration the way an entity is
checked against its kind (:func:`item_field_specs` is the declaration read as field specs).
"""

from __future__ import annotations

from typing import TYPE_CHECKING, cast

from a2kay.core.schema import FieldSpec
from a2kay.core.schema.field_types import parse as parse_field_type

if TYPE_CHECKING:
    from collections.abc import Mapping

LIST_KIND = "list"
ITEM_KIND = "list_item"


def item_field_declarations(list_fields: Mapping[str, object]) -> list[dict[str, object]]:
    """What a list's ``item_fields`` declare, each with a text ``name`` and a text ``type`` (``string`` when left out).

    An entry that is no mapping or names no field is not a declaration; the rest are returned as written.
    """
    raw = list_fields.get("item_fields")
    declared: list[object] = list(raw) if isinstance(raw, list) else []
    kept = [cast("dict[str, object]", d) for d in declared if isinstance(d, dict) and isinstance(d.get("name"), str) and d["name"]]
    return [{**d, "type": d["type"] if isinstance(d.get("type"), str) else "string"} for d in kept]


def item_field_specs(list_fields: Mapping[str, object]) -> tuple[FieldSpec, ...]:
    """The fields a list's ``item_fields`` declare, as field specs.

    A declaration that names no field, or whose type is outside the grammar, declares nothing:
    the list's own validation reports it, and the items of the list are not refused for it.
    """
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
