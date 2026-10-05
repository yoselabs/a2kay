"""The meta-schema: a packaged JSON Schema that validates a *type definition*.

Change 2 (`jsonschema-field-validation`, design D-3, §7 item 9). This is a2kay's
fixed bootstrap axiom — it ships in the package, never in a vault, so a vault cannot
weaken its own invariants. It validates the structure of a type YAML: a required non-empty ``when_to_use``
trigger (lean-ontology D-4); the ``fields``
list (each item has a ``name``; an optional ``type`` from the allowed token set; an
optional non-empty ``enum``) and relation
``cardinality`` tokens where present. Other
keys pass through (the meta-schema is deliberately not exhaustive over the whole schema).

The 10 bootstrap types are the conformance fixture: they MUST all pass.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, cast

from jsonschema import Draft202012Validator

from a2kay.core import file_pattern as fp
from a2kay.core.entity import SERVER_OWNED
from a2kay.core.field_types import parse as parse_field_type
from a2kay.core.field_types import type_token_error
from a2kay.core.schema import CARDINALITY_TOKENS
from a2kay.core.sensitivity import LEVELS

if TYPE_CHECKING:
    from collections.abc import Sequence

    from jsonschema.exceptions import ValidationError

# A single field definition, referenced recursively so nested ``object`` /
# ``list[object]`` sub-fields (nested-field-validation) validate at any depth.
_field_item: dict[str, Any] = {
    "type": "object",
    "required": ["name"],
    "properties": {
        "name": {"type": "string"},
        # ``type`` is optional (FieldSpec defaults to "string"). Its grammar (links,
        # inline kinds, ordered enums — ADR 0038) is checked by `_field_reasons`, which
        # names the malformed token; a JSON Schema pattern could only say "no match".
        "type": {"type": "string"},
        # What the graph records when an entity leaves the field out (ADR 0038).
        "default": {"type": ["string", "integer", "boolean"]},
        "required": {"type": "boolean"},
        "enum": {"type": "array", "minItems": 1},
        # The name of a list[string] field of the same kind whose values this one is among.
        "one_of": {"type": "string"},
        # Lifecycle classes over an enum's values (mcp-wire-v2 D17): `live`, `open`, `done`.
        "classes": {"type": "object", "additionalProperties": {"type": "array", "items": {"type": "string"}}},
        # A field whose value a read withholds below this level (entity-sensitivity).
        "sensitivity": {"enum": list(LEVELS)},
        # Nested sub-fields for object / list[object] types; each item is itself a
        # field definition (recursive).
        "fields": {"type": "array", "items": {"$ref": "#/$defs/field"}},
    },
}

META_SCHEMA: dict[str, Any] = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "type": "object",
    "required": ["name", "when_to_use"],
    # A kind stored inline in its owner's frontmatter has no file, so no pattern; it
    # names the field that titles its items instead (ADR 0038).
    "if": {"properties": {"storage": {"const": "inline"}}, "required": ["storage"]},
    "then": {"required": ["key"]},
    "else": {"required": ["file_pattern"]},
    "$defs": {"field": _field_item},
    "properties": {
        "name": {"type": "string"},
        "file_pattern": {"type": "string"},
        # Where an entity created with no parent goes, for a kind that may also nest
        # (ontology-v2 D9).
        "root_pattern": {"type": "string", "minLength": 1},
        # A one-line trigger describing when an agent should reach for this type
        # (lean-ontology D-4). Required and non-empty; its sole consumer is `intro`.
        "when_to_use": {"type": "string", "minLength": 1},
        # How an entity of this kind is usually written; `describe` returns it
        # (kinds-without-templates).
        "guidance": {"type": "string"},
        # Optional declared file shape (shape-and-convert). When present it MUST be
        # a known token; absence means "infer from file_pattern".
        "shape": {"enum": ["leaf", "container"]},
        "storage": {"enum": ["inline"]},
        "key": {"type": "string", "minLength": 1},
        # Optional projection declaration (attachment-projection D-1). When present
        # it MUST be a well-formed object; the only recognized property is the
        # optional string ``source_role`` (the attachment role that feeds the body).
        # A non-object (or a non-string ``source_role``) is rejected — the spec
        # requires a malformed projection to fail validation.
        "projection": {
            "type": "object",
            "properties": {
                "source_role": {"type": "string", "minLength": 1},
            },
        },
        "fields": {"type": "array", "items": {"$ref": "#/$defs/field"}},
        # What this kind contains: child kind → cardinality (strict-kind-fields). A child
        # is a file in this entity's folder; anything else this kind points at is a link
        # field.
        "children": {"type": "object", "additionalProperties": {"enum": sorted(CARDINALITY_TOKENS)}},
        # Fields no two entities of the kind share a value of (ontology-v2: a source's url).
        "unique": {"type": "array", "items": {"type": "string"}},
        # The fields a `find` row summarizes the entity by (mcp-wire-v2 D14), at most four.
        "summary": {"type": "array", "items": {"type": "string"}},
        # The datetime field(s) holding when it happened; the first non-empty is `when`.
        "time": {"anyOf": [{"type": "string", "minLength": 1}, {"type": "array", "items": {"type": "string"}, "minItems": 1}]},
        # The level every entity of the kind has at least (entity-sensitivity).
        "sensitivity": {"enum": list(LEVELS)},
        # What is required while a field has a value (ontology-v2 D9).
        "conditions": {
            "type": "array",
            "items": {
                "type": "object",
                "required": ["when"],
                "additionalProperties": False,
                "properties": {
                    "when": {
                        "type": "object",
                        "minProperties": 1,
                        "additionalProperties": {"anyOf": [{"type": "string"}, {"type": "array", "items": {"type": "string"}}]},
                    },
                    "require": {"type": "array", "items": {"type": "string"}},
                    "require_one_of": {"type": "array", "items": {"type": "string"}, "minItems": 2},
                    "require_section": {"type": "string", "minLength": 1},
                    "disallow": {"type": "object", "additionalProperties": {"type": "array", "items": {"type": "string"}}},
                },
            },
        },
    },
}

_META_VALIDATOR = Draft202012Validator(META_SCHEMA)


def _error_path(err: ValidationError) -> list[str]:
    """A json path as strings — the sort key and the label read the same thing.

    `list(err.path)` mixes property names with array indices, so ordering two errors
    could compare an `int` against a `str` and raise. Stringifying first cannot.
    """
    return [str(p) for p in cast("Sequence[object]", err.path)]


def validate_type_definition(raw: dict[str, Any]) -> list[str]:
    """Return meta-schema violation reasons for a type-definition dict (empty = valid).

    Each reason is a terse ``<json-path>:<message>`` string naming the offending
    location (e.g. the field with a bad ``type``), suitable for a validation finding.
    """
    reasons: list[str] = []
    for err in sorted(_META_VALIDATOR.iter_errors(raw), key=_error_path):
        loc = ".".join(_error_path(err)) or "<root>"
        reasons.append(f"{loc}:{err.message}")
    reasons.extend(_reserved_field_reasons(raw))
    reasons.extend(_position_reasons(raw))
    reasons.extend(_field_reasons(raw.get("fields"), "fields"))
    reasons.extend(_key_reasons(raw))
    reasons.extend(_replaced_key_reasons(raw))
    reasons.extend(_condition_reasons(raw))
    reasons.extend(_unique_reasons(raw))
    reasons.extend(_time_reasons(raw))
    reasons.extend(_summary_reasons(raw))
    return reasons


#: Most fields a kind's `summary` may name: a row stays one short string.
SUMMARY_MAX = 4


def _summary_reasons(raw: dict[str, Any]) -> list[str]:
    """Each ``summary`` entry names a top-level scalar or single-link field; at most four."""
    summary = raw.get("summary")
    if not isinstance(summary, list):
        return []
    named = cast("list[object]", summary)
    types: dict[object, object] = {f.get("name"): f.get("type", "string") for f in raw.get("fields") or () if isinstance(f, dict)}
    reasons: list[str] = []
    if len(named) > SUMMARY_MAX:
        reasons.append(f"summary:{named[SUMMARY_MAX]!r} is entry {SUMMARY_MAX + 1} — a summary names at most {SUMMARY_MAX} fields")
    for name in named:
        if name not in types:
            reasons.append(f"summary:{name!r} is not a field of this kind")
            continue
        token = types[name]
        parsed = parse_field_type(token) if isinstance(token, str) else None
        if parsed is None or parsed.is_list or parsed.node_kind is not None or token in {"object", "list[object]"}:
            reasons.append(f"summary:{name!r} is {token!r}; a summary names scalar or single-link fields only")
    return reasons


def _time_reasons(raw: dict[str, Any]) -> list[str]:
    """Each ``time:`` entry names a ``datetime`` field the kind declares."""
    time = raw.get("time")
    named: list[object] = [time] if isinstance(time, str) else cast("list[object]", time) if isinstance(time, list) else []
    types: dict[object, object] = {f.get("name"): f.get("type") for f in raw.get("fields") or () if isinstance(f, dict)}
    reasons: list[str] = []
    for name in named:
        if name not in types:
            reasons.append(f"time:{name!r} is not a field of this kind")
        elif types[name] != "datetime":
            reasons.append(f"time:{name!r} is {types[name]!r}, but a domain time must be a datetime field")
    return reasons


def _unique_reasons(raw: dict[str, Any]) -> list[str]:
    """A unique field is a field of the kind."""
    unique = raw.get("unique")
    if not isinstance(unique, list):
        return []
    names = {f.get("name") for f in raw.get("fields") or () if isinstance(f, dict)}
    return [f"unique:{name!r} is not a field of this kind" for name in cast("list[object]", unique) if name not in names]


def _condition_reasons(raw: dict[str, Any]) -> list[str]:
    """A condition reads and requires only fields the kind declares."""
    conditions = raw.get("conditions")
    if not isinstance(conditions, list):
        return []
    names = {f.get("name") for f in raw.get("fields") or () if isinstance(f, dict)}
    reasons: list[str] = []
    for i, item in enumerate(cast("list[object]", conditions)):
        if not isinstance(item, dict):
            continue
        rule = cast("dict[str, Any]", item)
        named: list[str] = []
        for key in ("when", "disallow"):
            if isinstance(rule.get(key), dict):
                named.extend(rule[key])
        for key in ("require", "require_one_of"):
            if isinstance(rule.get(key), list):
                named.extend(str(n) for n in rule[key])
        reasons.extend(f"conditions.{i}:{name!r} is not a field of this kind" for name in dict.fromkeys(named) if name not in names)
    return reasons


#: Keys a type definition used to carry, and what replaced each (ADR 0038).
REPLACED_KEYS: dict[str, str] = {
    "supports_statements": "declare a field `statements` of type `list[statement]`",
    "default_strength": "declare a `strength` field with a `default`",
    "required_relations": 'list contained kinds under `children:` (`timeline: "1"`); declare any other target as a link field',
    "allowed_relations": "list contained kinds under `children:` (`decision: 0..n`); declare any other target as a link field",
    "template": "a kind has no template: put writing advice in `guidance` and a starting value in the field's `default`",
}


def _replaced_key_reasons(raw: dict[str, Any]) -> list[str]:
    return [f"{key}:replaced — {instead}" for key, instead in REPLACED_KEYS.items() if key in raw]


def _field_reasons(fields: object, path: str) -> list[str]:
    """Each field's type is in the grammar, and its default is a value it accepts."""
    if not isinstance(fields, list):
        return []
    reasons: list[str] = []
    for i, item in enumerate(cast("list[object]", fields)):
        if not isinstance(item, dict):
            continue
        field = cast("dict[str, Any]", item)
        token = field.get("type", "string")
        if isinstance(token, str) and (error := type_token_error(token)):
            reasons.append(f"{path}.{i}.type:{error}")
        parsed = parse_field_type(token) if isinstance(token, str) else None
        values: list[object] = list((parsed.enum_order if parsed else None) or field.get("enum") or [])
        default = field.get("default")
        if default is not None and values and default not in values:
            reasons.append(f"{path}.{i}.default:{default!r} is not one of the field's values {values}")
        one_of = field.get("one_of")
        names = {f.get("name") for f in cast("list[object]", fields) if isinstance(f, dict)}
        if isinstance(one_of, str) and one_of not in names:
            reasons.append(f"{path}.{i}.one_of:{one_of!r} is not a field of this kind")
        reasons.extend(_class_reasons(field.get("classes"), values, f"{path}.{i}.classes"))
        reasons.extend(_field_reasons(field.get("fields"), f"{path}.{i}.fields"))
    return reasons


def _class_reasons(classes: object, values: list[object], path: str) -> list[str]:
    """Each class lists values of the field's enum, and no value is in two classes."""
    if not isinstance(classes, dict):
        return []
    if not values:
        return [f"{path}:classes group an enum's values, and this field has none"]
    reasons: list[str] = []
    seen: dict[object, str] = {}
    for name, members in cast("dict[str, object]", classes).items():
        listed: list[object] = cast("list[object]", members) if isinstance(members, list) else []
        for value in listed:
            if value not in values:
                reasons.append(f"{path}.{name}:{value!r} is not one of the field's values {values}")
            elif value in seen:
                reasons.append(f"{path}.{name}:{value!r} is already in class {seen[value]!r}")
            else:
                seen[value] = name
    return reasons


def _key_reasons(raw: dict[str, Any]) -> list[str]:
    """An inline kind's ``key`` names one of its own fields."""
    key = raw.get("key")
    if raw.get("storage") != "inline" or not isinstance(key, str):
        return []
    names = {f.get("name") for f in raw.get("fields") or () if isinstance(f, dict)}
    if key in names:
        return []
    return [f"key:{key!r} is not a field of {raw.get('name')!r} — the key titles each item, so it must be one"]


def _position_reasons(raw: dict[str, Any]) -> list[str]:
    """A ``{n}`` needs a ``{parent_path}`` (ADR 0036).

    ``{n}`` is a file's position among its siblings in one parent's folder. With no
    parent there is no folder to count within, and the number would quietly become a
    vault-wide counter — the id under another name.
    """
    pattern = raw.get("file_pattern")
    if not isinstance(pattern, str):
        return []
    names = set(fp.placeholders(pattern))
    if "n" in names and "parent_path" not in names:
        return [
            f"file_pattern:ordinal_without_parent — {{n}} is a position inside a parent's folder, and {pattern!r} has no {{parent_path}}"
        ]
    return []


#: Frontmatter field names an entity type may not declare. ``body`` is the entity's one
#: unstructured-content field, and ``EntityType.body`` already holds a POLICY for it
#: (optional | expected | none | derived). A frontmatter field of the same name would give
#: one entity two bodies, with nothing deciding which one a reader gets.
RESERVED_FIELD_NAMES: frozenset[str] = frozenset({"body"})

#: The virtual field every kind answers to in a query: its domain time, or ``created``
#: (02-time-and-order §5.1). A declared ``when`` would shadow it for one kind only.
VIRTUAL_TIME_FIELD = "when"


def _reserved_field_reasons(raw: dict[str, Any]) -> list[str]:
    """Reasons for any declared field whose name a2kay reserves.

    Expressed here rather than in the JSON meta-schema because the reservation is about
    what the WORD means to a2kay, not about the shape of the document — JSON Schema would
    state it as a `not`/`propertyNames` clause whose error message says nothing useful.
    """
    fields = raw.get("fields")
    if not isinstance(fields, list):
        return []
    reasons: list[str] = []
    inline = raw.get("storage") == "inline"
    for i, item in enumerate(fields):
        name = item.get("name") if isinstance(item, dict) else None
        if isinstance(name, str) and name in RESERVED_FIELD_NAMES:
            reasons.append(f"fields.{i}.name:'{name}' is a reserved name — it is the entity's body, not a frontmatter field")
        elif name == VIRTUAL_TIME_FIELD and not inline:
            reasons.append(f"fields.{i}.name:'{name}' is reserved — `when` is every kind's domain time; list your field under `time:`")
        # An inline item's `id` is the item's own; an entity's is the server's (D2).
        elif isinstance(name, str) and name in SERVER_OWNED and not inline:
            reasons.append(f"fields.{i}.name:'{name}' is written by the server, never as a field — a kind cannot declare it")
    return reasons


__all__ = ["META_SCHEMA", "RESERVED_FIELD_NAMES", "SUMMARY_MAX", "VIRTUAL_TIME_FIELD", "validate_type_definition"]
