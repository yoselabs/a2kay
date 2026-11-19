"""Compile a type's ``FieldSpec`` list to a JSON Schema for field-value validation.

Change 2 (`jsonschema-field-validation`, design D-1/D-2): the authored shape stays
``FieldSpec`` (terse YAML, keeps ADR 0022 form metadata); this module compiles it to
a JSON Schema validated by the ``jsonschema`` library. The compile is internal — authors
never hand-write JSON Schema.

Type-token mapping (fixed table, D-2):

    string      -> {"type": "string"}
    int         -> {"type": "integer"}
    float       -> {"type": "number"}
    bool        -> {"type": "boolean"}
    datetime    -> {"type": "string", "format": "kay-time"}
    list[string]-> {"type": "array", "items": {"type": "string"}}

``datetime`` accepts every form the read side reads as a time (``partial_time.interval``):
``2026``, ``2026-04``, ``2026-04-27`` or an ISO instant (``2026-04-27T10:00:00Z``). The real
KB stores bare and month-precision dates, and ``find`` filters by them, so a stricter
mapping would warn on values every reader accepts (write-values-fit-their-field).
``kay-time`` is our own format, registered on the shared checker via
:func:`format_checker` — never a silently-absent built-in.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from jsonschema import FormatChecker
from partial_time import interval

from a2kay.core.field_types import parse as parse_field_type
from a2kay.core.field_types import type_token_error

if TYPE_CHECKING:
    from collections.abc import Iterable

    from a2kay.core.schema import FieldSpec

# Fixed type-token → JSON Schema fragment. ``ALLOWED_TYPE_TOKENS`` is the meta-schema's
# allowed set (a type declaring any other token is malformed).
_TYPE_MAP: dict[str, dict[str, Any]] = {
    "string": {"type": "string"},
    "int": {"type": "integer"},
    "float": {"type": "number"},
    "bool": {"type": "boolean"},
    "datetime": {"type": "string", "format": "kay-time"},
    "list[string]": {"type": "array", "items": {"type": "string"}},
}

# The plain tokens the table above covers, plus the two nested ones. Links, inline kinds
# and ordered enums are a grammar rather than a set (ADR 0038): see
# :mod:`a2kay.core.field_types`, which the meta-schema asks through `type_token_error`.
ALLOWED_TYPE_TOKENS: frozenset[str] = frozenset(_TYPE_MAP) | frozenset({"object", "list[object]"})

# A single shared checker carrying our own ``kay-time`` format: what the read side reads as
# a time is what a ``datetime`` field holds.
_FORMAT_CHECKER = FormatChecker()

#: The forms a ``datetime`` field takes, in the words a refusal and ``find`` both use.
TIME_FORMS = "YYYY, YYYY-MM, YYYY-MM-DD or an ISO instant"


@_FORMAT_CHECKER.checks("kay-time")
def _is_time(value: object) -> bool:
    if not isinstance(value, str):
        return True  # non-strings are a `type` error, not a `format` error
    return interval(value) is not None


def format_checker() -> FormatChecker:
    """The shared ``FormatChecker``, carrying the ``kay-time`` format."""
    return _FORMAT_CHECKER


def _property_schema(field: FieldSpec) -> dict[str, Any]:
    # Nested types (nested-field-validation) recurse through field_schema over their
    # sub-fields. A nested type with no declared sub-fields compiles to an open object
    # (unconstrained) rather than erroring — lenient, matching the permissive posture.
    # A `list[<inline kind>]` field carries its inline kind's fields once the ontology
    # has loaded, so it compiles the same way.
    parsed = parse_field_type(field.type)
    if parsed is None:
        base = {"type": "string"}
    elif parsed.scalar == "object" or parsed.node_kind is not None:
        base = field_schema(field.fields) if field.fields else {"type": "object"}
    elif parsed.link_target is not None:
        # A link is a string here (validation hands a `Link` over as its anchor); whether
        # a value can be read as a link is `link_format`'s finding, which blocks, not a
        # `type_coerce` one, which warns.
        base = {"type": "string"}
    elif parsed.enum_order is not None:
        base = {"type": "string"}
    else:
        base = dict(_TYPE_MAP[parsed.scalar or "string"])
    values = field.allowed_values
    if parsed is not None and parsed.is_list:
        # An enum on a list or set limits each member.
        return {"type": "array", "items": {**base, "enum": list(values)} if values else base}
    if values:
        base = {**base, "enum": list(values)}
    if field.max_length is not None and base.get("type") == "string":
        base = {**base, "maxLength": field.max_length}
    return base


#: What "has content" means for a required field, in JSON Schema's own keywords
#: (required-means-content): a string with a non-space character, a list with an item,
#: a mapping with a key. ``null`` already fails the field's ``type``. ``0`` and ``false``
#: are values and pass.
_CONTENT: dict[str, dict[str, Any]] = {
    "string": {"minLength": 1, "pattern": r"\S"},
    "array": {"minItems": 1},
    "object": {"minProperties": 1},
}

#: The keywords :data:`_CONTENT` adds — a failure of one of them on a required field is
#: a missing value, not a wrong type.
CONTENT_KEYWORDS: frozenset[str] = frozenset(k for rule in _CONTENT.values() for k in rule)


def field_schema(fields: Iterable[FieldSpec]) -> dict[str, Any]:
    """Compile ``fields`` to a JSON Schema object.

    Undeclared properties are allowed here; ``undeclared_field`` reports them. A required
    field is ``required`` and must have content (:data:`_CONTENT`).
    """
    properties: dict[str, Any] = {}
    required: list[str] = []
    for f in fields:
        prop = _property_schema(f)
        if f.required:
            required.append(f.name)
            prop = {**prop, **_CONTENT.get(str(prop.get("type")), {})}
        properties[f.name] = prop
    schema: dict[str, Any] = {"type": "object", "properties": properties}
    if required:
        schema["required"] = required
    return schema


__all__ = ["ALLOWED_TYPE_TOKENS", "CONTENT_KEYWORDS", "TIME_FORMS", "field_schema", "format_checker", "type_token_error"]
