from __future__ import annotations

from a2kay.core.sensitivity import LEVELS

_field_item: dict[str, object] = {
    "type": "object",
    "required": ["name"],
    "properties": {
        "name": {"type": "string"},
        "type": {"type": "string"},
        "default": {"type": ["string", "integer", "boolean"]},
        "required": {"type": "boolean"},
        "enum": {"type": "array", "minItems": 1},
        "one_of": {"type": "string"},
        "max_length": {"type": "integer", "minimum": 1},
        "classes": {"type": "object", "additionalProperties": {"type": "array", "items": {"type": "string"}}},
        "sensitivity": {"enum": list(LEVELS)},
        "hint": {"type": "string", "minLength": 1},
        "standalone": {"type": "boolean"},
        "person_names": {"type": "boolean"},
        "retired": {"type": "string", "minLength": 1},
        "ui": {"type": "object", "additionalProperties": False, "properties": {"format": {"enum": ["duration"]}}},
        "fields": {"type": "array", "items": {"$ref": "#/$defs/field"}},
    },
}


META_SCHEMA: dict[str, object] = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "type": "object",
    "required": ["name", "when_to_use"],
    "if": {"properties": {"storage": {"const": "inline"}}, "required": ["storage"]},
    "then": {"required": ["key"]},
    "else": {"required": ["file_pattern", "shape", "id"]},
    "$defs": {"field": _field_item},
    "properties": {
        "name": {"type": "string"},
        "file_pattern": {"type": "string"},
        "id": {
            "type": "object",
            "required": ["type"],
            "additionalProperties": False,
            "properties": {"type": {"enum": ["number", "slug", "date", "instant", "given"]}},
        },
        "handle": {
            "type": "object",
            "required": ["format", "scope"],
            "additionalProperties": False,
            "properties": {"format": {"type": "string", "minLength": 1}, "scope": {"enum": ["parent"]}},
        },
        "root_pattern": {"type": "string", "minLength": 1},
        "when_to_use": {"type": "string", "minLength": 1},
        "guidance": {"type": "string"},
        "group": {"type": "string", "minLength": 1},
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
        "shape": {"enum": ["leaf", "container"]},
        "storage": {"enum": ["inline"]},
        "key": {"type": "string", "minLength": 1},
        "body": {"enum": ["expected", "none", "optional"]},
        "fields": {"type": "array", "items": {"$ref": "#/$defs/field"}},
        "parents": {"type": "array", "items": {"type": "string", "minLength": 1}, "uniqueItems": True},
        "unique": {
            "type": "array",
            "items": {"oneOf": [{"type": "string"}, {"type": "array", "items": {"type": "string"}, "minItems": 2}]},
        },
        "summary": {"type": "array", "items": {"type": "string"}},
        "time": {"anyOf": [{"type": "string", "minLength": 1}, {"type": "array", "items": {"type": "string"}, "minItems": 1}]},
        "sensitivity": {"enum": list(LEVELS)},
        "novelty": {
            "type": "object",
            "required": ["speaker"],
            "additionalProperties": False,
            "properties": {"speaker": {"type": "string", "minLength": 1}, "seen": {"type": "string", "minLength": 1}},
        },
        "action_items": {"type": "string", "minLength": 1},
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
        "anchors": {"type": "array", "items": {"type": "string"}, "minItems": 2},
        "at_most_one": {
            "type": "array",
            "items": {
                "type": "object",
                "required": ["fields"],
                "additionalProperties": False,
                "properties": {"fields": {"type": "array", "items": {"type": "string"}, "minItems": 2}},
            },
        },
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
                    "warn": {"type": "array", "items": {"type": "string"}},
                    "require_section": {"type": "string", "minLength": 1},
                    "hint": {"type": "string", "minLength": 1},
                    "disallow": {"type": "object", "additionalProperties": {"type": "array", "items": {"type": "string"}}},
                    "body": {"enum": ["optional"]},
                },
            },
        },
    },
}
