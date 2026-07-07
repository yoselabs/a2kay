"""Compile a type's ``FieldSpec`` list to a JSON Schema for field-value validation.

Change 2 (`jsonschema-field-validation`, design D-1/D-2): the authored shape stays
``FieldSpec`` (terse YAML, keeps ADR 0022 form metadata); this module compiles it to
a JSON Schema validated by the ``jsonschema`` library. The compile is internal — authors
never hand-write JSON Schema.

Type-token mapping (fixed table, D-2):

    string      -> {"type": "string"}
    int         -> {"type": "integer"}
    bool        -> {"type": "boolean"}
    datetime    -> {"type": "string", "anyOf": [{"format": "date"}, {"format": "date-time"}]}
    list[string]-> {"type": "array", "items": {"type": "string"}}

``datetime`` accepts an ISO **date** (``2026-04-27``) or a full **date-time**
(``2026-04-27T10:00:00Z``). The real KB stores bare dates (e.g. adr ``date:``), so a
strict ``date-time``-only mapping would false-warn on every ADR (Change 2 task 6.1). The
``date-time`` format is not in ``jsonschema``'s default checker set (it needs an optional
dependency), so we register our own checker via :func:`format_checker` — never relying on
a silently-absent built-in.
"""

from __future__ import annotations

import datetime as _dt
from typing import TYPE_CHECKING, Any

from jsonschema import FormatChecker

if TYPE_CHECKING:
    from collections.abc import Iterable

    from a2kay.core.schema import FieldSpec

# Fixed type-token → JSON Schema fragment. ``ALLOWED_TYPE_TOKENS`` is the meta-schema's
# allowed set (a type declaring any other token is malformed).
_TYPE_MAP: dict[str, dict[str, Any]] = {
    "string": {"type": "string"},
    "int": {"type": "integer"},
    "bool": {"type": "boolean"},
    "datetime": {"type": "string", "anyOf": [{"format": "date"}, {"format": "date-time"}]},
    "list[string]": {"type": "array", "items": {"type": "string"}},
}

# ``object`` / ``list[object]`` (nested-field-validation) are not static fragments —
# their schema depends on sub-fields, so ``_property_schema`` special-cases them to
# recurse. They are allowed tokens (meta-schema accepts them) but absent from _TYPE_MAP.
_NESTED_TYPE_TOKENS: frozenset[str] = frozenset({"object", "list[object]"})

ALLOWED_TYPE_TOKENS: frozenset[str] = frozenset(_TYPE_MAP) | _NESTED_TYPE_TOKENS

# A single shared checker: the built-in ``date`` checker + our own ``date-time`` (the
# built-in requires an optional package and is otherwise a no-op that accepts anything).
_FORMAT_CHECKER = FormatChecker()


@_FORMAT_CHECKER.checks("date-time", raises=ValueError)
def _is_date_time(value: object) -> bool:
    if not isinstance(value, str):
        return True  # non-strings are a `type` error, not a `format` error
    _dt.datetime.fromisoformat(value.replace("Z", "+00:00"))
    return True


def format_checker() -> FormatChecker:
    """The shared ``FormatChecker`` (built-in ``date`` + custom ``date-time``)."""
    return _FORMAT_CHECKER


def _property_schema(field: FieldSpec) -> dict[str, Any]:
    # Nested types (nested-field-validation) recurse through field_schema over their
    # sub-fields. A nested type with no declared sub-fields compiles to an open object
    # (unconstrained) rather than erroring — lenient, matching the permissive posture.
    if field.type == "object":
        return field_schema(field.fields) if field.fields else {"type": "object"}
    if field.type == "list[object]":
        items = field_schema(field.fields) if field.fields else {"type": "object"}
        return {"type": "array", "items": items}
    base = dict(_TYPE_MAP.get(field.type, {"type": "string"}))
    if field.enum:
        base["enum"] = list(field.enum)
    return base


def field_schema(fields: Iterable[FieldSpec]) -> dict[str, Any]:
    """Compile ``fields`` to a JSON Schema object.

    Undeclared properties are allowed (frontmatter carries id/type/title/tags and
    other keys the ontology does not model as fields). Only declared fields are typed.
    """
    properties: dict[str, Any] = {}
    required: list[str] = []
    for f in fields:
        properties[f.name] = _property_schema(f)
        if f.required:
            required.append(f.name)
    schema: dict[str, Any] = {"type": "object", "properties": properties}
    if required:
        schema["required"] = required
    return schema


__all__ = ["ALLOWED_TYPE_TOKENS", "field_schema", "format_checker"]
