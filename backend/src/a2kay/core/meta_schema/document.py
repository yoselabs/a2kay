"""The meta-schema document: the JSON Schema a type definition is validated against."""

from __future__ import annotations

from a2kay.core.sensitivity import LEVELS

# A single field definition, referenced recursively so nested ``object`` /
# ``list[object]`` sub-fields (nested-field-validation) validate at any depth.
_field_item: dict[str, object] = {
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
        # The most characters a string value may hold; a longer one is refused naming the limit.
        "max_length": {"type": "integer", "minimum": 1},
        # Lifecycle classes over an enum's values (mcp-wire-v2 D17): `live`, `open`, `done`.
        "classes": {"type": "object", "additionalProperties": {"type": "array", "items": {"type": "string"}}},
        # A field whose value a read withholds below this level (entity-sensitivity).
        "sensitivity": {"enum": list(LEVELS)},
        # What a refusal of the missing required value tells the writer to do (ADR 0055).
        "hint": {"type": "string", "minLength": 1},
        # The value must read on its own: no pronoun or relative date (ADR 0055).
        "standalone": {"type": "boolean"},
        # The strings are person names: a first name that several persons answer to is refused (ADR 0076).
        "person_names": {"type": "boolean"},
        # The field is retired: read as before, refused on write; the text says what to write instead (ADR 0075).
        "retired": {"type": "string", "minLength": 1},
        # What the owner UI may be told about the field (ADR 0082): a unit the type cannot say.
        "ui": {"type": "object", "additionalProperties": False, "properties": {"format": {"enum": ["duration"]}}},
        # Nested sub-fields for object / list[object] types; each item is itself a
        # field definition (recursive).
        "fields": {"type": "array", "items": {"$ref": "#/$defs/field"}},
    },
}


META_SCHEMA: dict[str, object] = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "type": "object",
    "required": ["name", "when_to_use"],
    # A kind stored inline in its owner's frontmatter has no file, so no pattern; it
    # names the field that titles its items instead (ADR 0038).
    "if": {"properties": {"storage": {"const": "inline"}}, "required": ["storage"]},
    "then": {"required": ["key"]},
    "else": {"required": ["file_pattern", "shape", "id"]},
    "$defs": {"field": _field_item},
    "properties": {
        "name": {"type": "string"},
        "file_pattern": {"type": "string"},
        # What an id of the kind is (ADR 0050): authored on every file kind, never defaulted. The
        # interlocks with the file pattern are `_id_reasons`.
        "id": {
            "type": "object",
            "required": ["type"],
            "additionalProperties": False,
            "properties": {"type": {"enum": ["number", "slug", "date", "instant", "given"]}},
        },
        # How people number the kind inside its parent (ADR 0050); `_handle_reasons` holds the rest.
        "handle": {
            "type": "object",
            "required": ["format", "scope"],
            "additionalProperties": False,
            "properties": {"format": {"type": "string", "minLength": 1}, "scope": {"enum": ["parent"]}},
        },
        # Where an entity created with no parent goes, for a kind that may also nest
        # (ontology-v2 D9).
        "root_pattern": {"type": "string", "minLength": 1},
        # A one-line trigger describing when an agent should reach for this type
        # (lean-ontology D-4). Required and non-empty; its sole consumer is `intro`.
        "when_to_use": {"type": "string", "minLength": 1},
        # How an entity of this kind is usually written; `describe` returns it
        # (kinds-without-templates).
        "guidance": {"type": "string"},
        # The word that files the kind in `intro`'s first screen (ADR 0068); the plugin says what each group is for.
        "group": {"type": "string", "minLength": 1},
        # Hints for the owner UI (ADR 0082): never a look. `ui_reasons` checks every name against the kind's own fields.
        "ui": {
            "type": "object",
            "additionalProperties": False,
            "properties": {
                "order": {"type": "array", "items": {"type": "string", "minLength": 1}, "uniqueItems": True},
                "together": {
                    "type": "array",
                    "items": {"type": "array", "items": {"type": "string", "minLength": 1}, "minItems": 2, "uniqueItems": True},
                },
                "hide": {"type": "array", "items": {"type": "string", "minLength": 1}, "uniqueItems": True},
                "options": {
                    "type": "object",
                    "additionalProperties": False,
                    "properties": {
                        "board": {"type": "string", "minLength": 1},
                        "open": {"type": "string", "minLength": 1},
                        "sort": {"type": "string", "minLength": 1},
                        "calendar": {"type": "boolean"},
                    },
                },
                "queue": {
                    "type": "object",
                    "additionalProperties": False,
                    "properties": {
                        "status": {"type": "string", "minLength": 1},
                        "waiting": {"type": "string", "minLength": 1},
                        "empty": {"type": "string", "minLength": 1},
                        "owner": {"type": "string", "minLength": 1},
                        "due": {"type": "string", "minLength": 1},
                    },
                },
            },
        },
        # The calls that answer the kind's everyday questions, shown by `intro(kinds=[…])` (ADR 0068): data, so each
        # surface spells them. `_route_reasons` holds the count; the loader checks what a route names exists.
        "routes": {
            "type": "array",
            "items": {
                "type": "object",
                "required": ["ask", "verb"],
                "additionalProperties": False,
                "properties": {
                    "ask": {"type": "string", "minLength": 1},
                    "verb": {"type": "string", "minLength": 1},
                    "args": {"type": "object"},
                },
            },
        },
        # The declared file shape (shape-and-convert); required on a file kind.
        "shape": {"enum": ["leaf", "container"]},
        "storage": {"enum": ["inline"]},
        "key": {"type": "string", "minLength": 1},
        # What the body is for: `expected` (refused empty, unless a condition says `body: optional`),
        # `none` (refused written), `optional`.
        "body": {"enum": ["expected", "none", "optional"]},
        "fields": {"type": "array", "items": {"$ref": "#/$defs/field"}},
        # The kinds this kind may live under (ADR 0042 item 14). A child is a file in its
        # parent's folder; anything else this kind points at is a link field.
        "parents": {"type": "array", "items": {"type": "string", "minLength": 1}, "uniqueItems": True},
        # Fields no two entities of the kind share a value of (ontology-v2: a source's url).
        # A list of two or more fields is a compound group, refused only when every member matches (ADR 0090).
        "unique": {
            "type": "array",
            "items": {"oneOf": [{"type": "string"}, {"type": "array", "items": {"type": "string"}, "minItems": 2}]},
        },
        # The fields a `find` row summarizes the entity by (mcp-wire-v2 D14), at most four.
        "summary": {"type": "array", "items": {"type": "string"}},
        # The datetime field(s) holding when it happened; the first non-empty is `when`.
        "time": {"anyOf": [{"type": "string", "minLength": 1}, {"type": "array", "items": {"type": "string"}, "minItems": 1}]},
        # The level every entity of the kind has at least (entity-sensitivity).
        "sensitivity": {"enum": list(LEVELS)},
        # A create returns near matches by this speaker field (ADR 0055).
        "novelty": {
            "type": "object",
            "required": ["speaker"],
            "additionalProperties": False,
            "properties": {"speaker": {"type": "string", "minLength": 1}, "seen": {"type": "string", "minLength": 1}},
        },
        # The body section holding action items in the grammar (ADR 0075).
        "action_items": {"type": "string", "minLength": 1},
        # Exactly one of several fields has content (ADR 0062).
        "exactly_one": {
            "type": "array",
            "items": {
                "type": "object",
                "required": ["fields"],
                "additionalProperties": False,
                "properties": {
                    "fields": {"type": "array", "items": {"type": "string"}, "minItems": 2},
                    "hint": {"type": "string"},
                },
            },
        },
        # At least one of several fields has content (ADR 0065).
        "any_of": {
            "type": "array",
            "items": {
                "type": "object",
                "required": ["fields"],
                "additionalProperties": False,
                "properties": {
                    "fields": {"type": "array", "items": {"type": "string"}, "minItems": 2},
                    "hint": {"type": "string"},
                },
            },
        },
        # The fields a claim stands on (ADR 0062, 0065): one rule, expanded by the kind model.
        "anchors": {"type": "array", "items": {"type": "string"}, "minItems": 2},
        # No more than one of several fields has content (ADR 0065).
        "at_most_one": {
            "type": "array",
            "items": {
                "type": "object",
                "required": ["fields"],
                "additionalProperties": False,
                "properties": {"fields": {"type": "array", "items": {"type": "string"}, "minItems": 2}},
            },
        },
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
                        "additionalProperties": {
                            "anyOf": [{"type": "string"}, {"type": "boolean"}, {"type": "array", "items": {"type": "string"}}]
                        },
                    },
                    "require": {"type": "array", "items": {"type": "string"}},
                    "require_one_of": {"type": "array", "items": {"type": "string"}, "minItems": 2},
                    # Fields whose absence is advice while the rule holds (`WARN_MISSING` names the allowed ones).
                    "warn": {"type": "array", "items": {"type": "string"}},
                    "require_section": {"type": "string", "minLength": 1},
                    # How to satisfy `require_one_of`, said in the refusal.
                    "hint": {"type": "string", "minLength": 1},
                    "disallow": {"type": "object", "additionalProperties": {"type": "array", "items": {"type": "string"}}},
                    # While the rule holds, an `expected` body may stay empty (`_condition_reasons`).
                    "body": {"enum": ["optional"]},
                },
            },
        },
    },
}
