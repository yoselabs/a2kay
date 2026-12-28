from __future__ import annotations

from typing import TYPE_CHECKING

from jsonschema import FormatChecker
from partial_time import interval

from a2kay.core.schema.field_types import parse as parse_field_type
from a2kay.core.schema.field_types import type_token_error

if TYPE_CHECKING:
    from collections.abc import Iterable

    from a2kay.core.schema import FieldSpec

_TYPE_MAP: dict[str, dict[str, object]] = {
    "string": {"type": "string"},
    "int": {"type": "integer"},
    "float": {"type": "number"},
    "bool": {"type": "boolean"},
    "datetime": {"type": "string", "format": "kay-time"},
    "list[string]": {"type": "array", "items": {"type": "string"}},
}

ALLOWED_TYPE_TOKENS: frozenset[str] = frozenset(_TYPE_MAP) | frozenset({"object", "list[object]"})

_FORMAT_CHECKER = FormatChecker()

TIME_FORMS = "YYYY, YYYY-MM, YYYY-MM-DD or an ISO instant"


@_FORMAT_CHECKER.checks("kay-time")
def _is_time(value: object) -> bool:
    if not isinstance(value, str):
        return True
    return interval(value) is not None


def format_checker() -> FormatChecker:
    return _FORMAT_CHECKER


def _property_schema(field: FieldSpec) -> dict[str, object]:
    parsed = parse_field_type(field.type)
    base: dict[str, object]
    if parsed is None:
        base = {"type": "string"}
    elif parsed.scalar == "object" or parsed.node_kind is not None:
        base = field_schema(field.fields) if field.fields else {"type": "object"}
    elif parsed.link_target is not None or parsed.enum_order is not None:
        base = {"type": "string"}
    else:
        base = dict(_TYPE_MAP[parsed.scalar or "string"])
    if parsed is not None and parsed.is_list:
        return {"type": "array", "items": base}
    values = field.allowed_values
    if values:
        base = {**base, "enum": list(values)}
    if field.max_length is not None and base.get("type") == "string":
        base = {**base, "maxLength": field.max_length}
    return base


_CONTENT: dict[str, dict[str, object]] = {
    "string": {"minLength": 1, "pattern": r"\S"},
    "array": {"minItems": 1},
    "object": {"minProperties": 1},
}

CONTENT_KEYWORDS: frozenset[str] = frozenset(k for rule in _CONTENT.values() for k in rule)


def field_schema(fields: Iterable[FieldSpec]) -> dict[str, object]:
    properties: dict[str, object] = {}
    required: list[str] = []
    for f in fields:
        prop = _property_schema(f)
        if f.required:
            required.append(f.name)
            prop = {**prop, **_CONTENT.get(str(prop.get("type")), {})}
        properties[f.name] = prop
    schema: dict[str, object] = {"type": "object", "properties": properties}
    if required:
        schema["required"] = required
    return schema


__all__ = ["ALLOWED_TYPE_TOKENS", "CONTENT_KEYWORDS", "TIME_FORMS", "field_schema", "format_checker", "type_token_error"]
