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
from a2kay.core.field_schema import ALLOWED_TYPE_TOKENS
from a2kay.core.schema import CARDINALITY_TOKENS

if TYPE_CHECKING:
    from collections.abc import Sequence

    from jsonschema.exceptions import ValidationError

_relation_item: dict[str, Any] = {
    "type": "object",
    "properties": {
        "name": {"type": "string"},
        # The relation's target entity type (``None`` = "any type"). OKF key ``type``
        # (okf-type-rename); the ontology YAML codec persists/reads it under this key.
        "type": {"type": ["string", "null"]},
        "cardinality": {"enum": sorted(CARDINALITY_TOKENS)},
    },
}

# A single field definition, referenced recursively so nested ``object`` /
# ``list[object]`` sub-fields (nested-field-validation) validate at any depth.
_field_item: dict[str, Any] = {
    "type": "object",
    "required": ["name"],
    "properties": {
        "name": {"type": "string"},
        # ``type`` is optional (FieldSpec defaults to "string"); when present it
        # MUST be an allowed token (now including ``object`` / ``list[object]``).
        "type": {"enum": sorted(ALLOWED_TYPE_TOKENS)},
        "required": {"type": "boolean"},
        "enum": {"type": "array", "minItems": 1},
        # Nested sub-fields for object / list[object] types; each item is itself a
        # field definition (recursive).
        "fields": {"type": "array", "items": {"$ref": "#/$defs/field"}},
    },
}

META_SCHEMA: dict[str, Any] = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "type": "object",
    "required": ["name", "file_pattern", "when_to_use"],
    "$defs": {"field": _field_item},
    "properties": {
        "name": {"type": "string"},
        "file_pattern": {"type": "string"},
        # A one-line trigger describing when an agent should reach for this type
        # (lean-ontology D-4). Required and non-empty; its sole consumer is `intro`.
        "when_to_use": {"type": "string", "minLength": 1},
        # Optional declared file shape (shape-and-convert). When present it MUST be
        # a known token; absence means "infer from file_pattern".
        "shape": {"enum": ["leaf", "container"]},
        # Opt-in to the canonical statements field (statement-primitive). Boolean flag;
        # the ontology store injects the field, so no nested block is declared here.
        "supports_statements": {"type": "boolean"},
        # Optional default evidence strength (evidence-strength-and-basis). When
        # present it MUST be one of the two evidence tiers; the floor ``asserted`` is
        # a derived basis value, not a declarable default.
        "default_strength": {"enum": ["corroborated", "documented"]},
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
        "required_relations": {"type": "array", "items": _relation_item},
        "allowed_relations": {"type": "array", "items": _relation_item},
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
    return reasons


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
    for i, item in enumerate(fields):
        name = item.get("name") if isinstance(item, dict) else None
        if isinstance(name, str) and name in RESERVED_FIELD_NAMES:
            reasons.append(f"fields.{i}.name:'{name}' is a reserved name — it is the entity's body, not a frontmatter field")
    return reasons


__all__ = ["META_SCHEMA", "RESERVED_FIELD_NAMES", "validate_type_definition"]
