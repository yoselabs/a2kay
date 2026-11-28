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

import re
from typing import TYPE_CHECKING, Any, cast

from jsonschema import Draft202012Validator

from a2kay.core import file_pattern as fp
from a2kay.core.entity import SERVER_OWNED
from a2kay.core.field_types import parse as parse_field_type
from a2kay.core.field_types import type_token_error
from a2kay.core.schema import WARN_MISSING
from a2kay.core.sensitivity import LEVELS

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence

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

META_SCHEMA: dict[str, Any] = {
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
        # Hints for the owner UI (ADR 0082): never a look. `_ui_reasons` checks every name against the kind's own fields.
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
    reasons.extend(_id_reasons(raw))
    reasons.extend(_handle_reasons(raw))
    reasons.extend(_field_reasons(raw.get("fields"), "fields"))
    reasons.extend(_key_reasons(raw))
    reasons.extend(_condition_reasons(raw))
    reasons.extend(_exactly_one_reasons(raw))
    reasons.extend(_field_set_rule_reasons(raw, "any_of"))
    reasons.extend(_field_set_rule_reasons(raw, "at_most_one"))
    reasons.extend(_anchors_reasons(raw))
    reasons.extend(_unique_reasons(raw))
    reasons.extend(_time_reasons(raw))
    reasons.extend(_summary_reasons(raw))
    reasons.extend(_route_reasons(raw))
    reasons.extend(_ui_reasons(raw))
    return reasons


#: The names a list's `sort` may use besides the kind's own fields: the columns every entity has.
_SORT_COLUMNS = frozenset({"when", "created", "updated", "title", "id"})


def _ui_reasons(raw: dict[str, Any]) -> list[str]:
    """Every field a ``ui`` hint names is one the kind declares, of the type the hint needs (ADR 0082)."""
    fields: dict[object, dict[str, Any]] = {f.get("name"): f for f in raw.get("fields") or () if isinstance(f, dict)}
    reasons = _ui_field_reasons(fields)
    ui = raw.get("ui")
    if not isinstance(ui, dict):
        return reasons
    hints = cast("dict[str, Any]", ui)

    def known(where: str, name: object) -> bool:
        if name in fields:
            return True
        reasons.append(f"ui.{where}:{name!r} is not a field of this kind")
        return False

    reasons.extend(_ui_together_reasons(hints.get("together"), known))
    options = hints.get("options")
    if isinstance(options, dict):
        reasons.extend(_ui_options_reasons(cast("dict[str, Any]", options), fields, known))
    queue = hints.get("queue")
    if isinstance(queue, dict):
        reasons.extend(_ui_queue_reasons(cast("dict[str, Any]", queue), fields, known))
    return reasons


def _ui_field_reasons(fields: dict[object, dict[str, Any]]) -> list[str]:
    """A ``duration`` format sits on a number field."""
    return [
        f"fields.{name}.ui:{name!r} is {field.get('type', 'string')!r}, but a duration format needs a number field"
        for name, field in fields.items()
        if isinstance(field.get("ui"), dict) and field["ui"].get("format") == "duration" and field.get("type") not in {"int", "float"}
    ]


def _ui_together_reasons(together: object, known: Callable[[str, object], bool]) -> list[str]:
    """Each field of a ``together`` group is declared by the kind, and in one group only."""
    reasons: list[str] = []
    seen: set[object] = set()
    for group in cast("list[object]", together) if isinstance(together, list) else ():
        for name in cast("list[object]", group) if isinstance(group, list) else ():
            if known("together", name) and name in seen:
                reasons.append(f"ui.together:{name!r} is in two groups — a field is shown once")
            seen.add(name)
    return reasons


def _ui_options_reasons(options: dict[str, Any], fields: dict[object, dict[str, Any]], known: Callable[[str, object], bool]) -> list[str]:
    """``board`` names an enum field; ``sort`` a field or a column every entity has."""
    reasons: list[str] = []
    board = options.get("board")
    if board is not None and known("options.board", board):
        field = fields[board]
        if not (field.get("enum") or str(field.get("type", "")).startswith("enum[")):
            reasons.append(f"ui.options.board:{board!r} is not an enum field — a board groups by one")
    sort = options.get("sort")
    if isinstance(sort, str) and sort.removeprefix("-") not in _SORT_COLUMNS:
        known("options.sort", sort.removeprefix("-"))
    return reasons


def _ui_queue_reasons(queue: dict[str, Any], fields: dict[object, dict[str, Any]], known: Callable[[str, object], bool]) -> list[str]:
    """A queue waits by a class (``status`` and ``waiting``) or while a field is empty (``empty``), never both nor neither;
    the fields it names exist, and ``due`` is a datetime."""
    reasons: list[str] = []
    by_class = "status" in queue or "waiting" in queue
    if by_class == ("empty" in queue):
        reasons.append("ui.queue: say either status and waiting, or empty — exactly one way of waiting")
    elif by_class:
        status = queue.get("status")
        if "waiting" not in queue or "status" not in queue:
            reasons.append("ui.queue: status and waiting go together")
        elif known("queue.status", status):
            classes = fields[status].get("classes") or {}
            if queue.get("waiting") not in classes:
                reasons.append(f"ui.queue:{queue.get('waiting')!r} is not a class of {status!r} — its classes are {sorted(classes)}")
    else:
        known("queue.empty", queue.get("empty"))
    if "owner" in queue:
        known("queue.owner", queue.get("owner"))
    due = queue.get("due")
    if due is not None and known("queue.due", due) and fields[due].get("type") != "datetime":
        reasons.append(f"ui.queue.due:{due!r} is {fields[due].get('type', 'string')!r}, but a due date must be a datetime field")
    return reasons


#: Most routes a kind declares: they ride in every `intro(kinds=[…])` of it.
ROUTES_MAX = 3


def _route_reasons(raw: dict[str, Any]) -> list[str]:
    """A kind declares at most :data:`ROUTES_MAX` routes."""
    routes = raw.get("routes")
    count = len(cast("list[object]", routes)) if isinstance(routes, list) else 0
    return [f"routes:{count} routes — a kind declares at most {ROUTES_MAX}"] if count > ROUTES_MAX else []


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
    members = [m for entry in cast("list[object]", unique) for m in (cast("list[object]", entry) if isinstance(entry, list) else [entry])]
    return [f"unique:{name!r} is not a field of this kind" for name in members if name not in names]


def _exactly_one_reasons(raw: dict[str, Any]) -> list[str]:
    """An ``exactly_one`` rule names only fields the kind declares."""
    rules = raw.get("exactly_one")
    if not isinstance(rules, list):
        return []
    names = {f.get("name") for f in raw.get("fields") or () if isinstance(f, dict)}
    reasons: list[str] = []
    for i, item in enumerate(cast("list[object]", rules)):
        listed = cast("dict[str, Any]", item).get("fields") if isinstance(item, dict) else None
        if isinstance(listed, list):
            reasons.extend(f"exactly_one.{i}:{n!r} is not a field of this kind" for n in cast("list[object]", listed) if n not in names)
    return reasons


def _field_set_rule_reasons(raw: dict[str, Any], key: str) -> list[str]:
    """An ``any_of`` or ``at_most_one`` rule names only fields the kind declares."""
    rules = raw.get(key)
    if not isinstance(rules, list):
        return []
    names = {f.get("name") for f in raw.get("fields") or () if isinstance(f, dict)}
    reasons: list[str] = []
    for i, item in enumerate(cast("list[object]", rules)):
        listed = cast("dict[str, Any]", item).get("fields") if isinstance(item, dict) else None
        if isinstance(listed, list):
            reasons.extend(f"{key}.{i}:{n!r} is not a field of this kind" for n in cast("list[object]", listed) if n not in names)
    return reasons


def _anchors_reasons(raw: dict[str, Any]) -> list[str]:
    """The ``anchors`` list names only fields the kind declares."""
    listed = raw.get("anchors")
    if not isinstance(listed, list):
        return []
    names = {f.get("name") for f in raw.get("fields") or () if isinstance(f, dict)}
    return [f"anchors:{n!r} is not a field of this kind" for n in cast("list[object]", listed) if n not in names]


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
        for key in ("require", "require_one_of", "warn"):
            if isinstance(rule.get(key), list):
                named.extend(str(n) for n in rule[key])
        reasons.extend(f"conditions.{i}:{name!r} is not a field of this kind" for name in dict.fromkeys(named) if name not in names)
        reasons.extend(
            f"conditions.{i}:warn names {name!r}, which has no advice check"
            for name in cast("list[object]", rule.get("warn") or [])
            if name not in WARN_MISSING
        )
        if rule.get("body") is not None and raw.get("body") != "expected":
            reasons.append(f"conditions.{i}:body: optional relaxes `body: expected`, which this kind does not declare")
    return reasons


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
        if field.get("max_length") is not None and not (parsed is not None and parsed.scalar == "string" and not parsed.is_list):
            reasons.append(f"{path}.{i}.max_length:only a `string` field has a length; this one is {token!r}")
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


def _id_reasons(raw: dict[str, Any]) -> list[str]:
    """The interlocks between a kind's ``id`` and its file pattern (ADR 0050).

    ``{n}`` is no placeholder (a number under a parent is a ``handle``, and a file's id is
    ``{id}``). A ``number``, ``date`` or ``instant`` id is written in the name through
    ``{id}``; a ``slug`` through ``{slug}`` or ``{id}``.
    """
    pattern = raw.get("file_pattern")
    if not isinstance(pattern, str):
        return []
    patterns = [pattern, *([raw["root_pattern"]] if isinstance(raw.get("root_pattern"), str) else [])]
    reasons: list[str] = [
        f"file_pattern:ordinal_placeholder — {{n}} is gone; {text!r} names the id with {{id}}, and a number under a parent is a `handle`"
        for text in patterns
        if "n" in fp.placeholders(text)
    ]
    spec = raw.get("id")
    if not isinstance(spec, dict):
        return reasons
    kind = cast("dict[str, Any]", spec).get("type")
    names = set(fp.placeholders(pattern))
    if kind in {"number", "date", "instant"} and "id" not in names:
        reasons.append(f"id.type:{kind} is written in the file name, and {pattern!r} has no {{id}}")
    if kind == "slug" and not {"id", "slug"} & names:
        reasons.append(f"id.type:slug is written in the file name, and {pattern!r} has neither {{slug}} nor {{id}}")
    return reasons


def _handle_reasons(raw: dict[str, Any]) -> list[str]:
    """A handle needs a parent to number under and a ``{n}`` slot to show the number in."""
    handle = raw.get("handle")
    if not isinstance(handle, dict):
        return []
    declared = cast("dict[str, Any]", handle)
    reasons: list[str] = []
    parents = raw.get("parents")
    if not isinstance(parents, list) or not parents:
        reasons.append("handle:numbered per parent, and this kind declares no `parents`")
    text = declared.get("format")
    if isinstance(text, str) and not re.search(r"\{n(?::\d+)?\}", text):
        reasons.append(f"handle.format:{text!r} has no {{n}} or {{n:04}} slot for the number")
    return reasons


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
        elif name == "unmatched_speakers":
            reasons.append(f"fields.{i}.name:'{name}' is reserved — computed from speaker labels without a person, never authored")
        # An inline item's `id` is the item's own; an entity's is the server's (D2).
        elif isinstance(name, str) and name in SERVER_OWNED and not inline:
            reasons.append(f"fields.{i}.name:'{name}' is written by the server, never as a field — a kind cannot declare it")
    return reasons


__all__ = ["META_SCHEMA", "RESERVED_FIELD_NAMES", "SUMMARY_MAX", "VIRTUAL_TIME_FIELD", "validate_type_definition"]
