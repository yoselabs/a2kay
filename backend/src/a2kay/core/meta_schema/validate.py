from __future__ import annotations

import re
from typing import TYPE_CHECKING, cast

from jsonschema import Draft202012Validator

from a2kay.core.entity import SERVER_OWNED
from a2kay.core.files import file_pattern as fp
from a2kay.core.schema import WARN_MISSING
from a2kay.core.schema.field_types import parse as parse_field_type
from a2kay.core.schema.field_types import type_token_error

if TYPE_CHECKING:
    from collections.abc import Sequence

    from jsonschema.exceptions import ValidationError

from a2kay.core.meta_schema.document import META_SCHEMA
from a2kay.core.meta_schema.fields import declared_fields
from a2kay.core.meta_schema.ui_rules import ui_reasons

_META_VALIDATOR = Draft202012Validator(META_SCHEMA)


def _error_path(err: ValidationError) -> list[str]:
    return [str(p) for p in cast("Sequence[object]", err.path)]


def validate_type_definition(raw: dict[str, object]) -> list[str]:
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
    reasons.extend(ui_reasons(raw))
    return reasons


ROUTES_MAX = 3


def _route_reasons(raw: dict[str, object]) -> list[str]:
    routes = raw.get("routes")
    count = len(cast("list[object]", routes)) if isinstance(routes, list) else 0
    return [f"routes:{count} routes — a kind declares at most {ROUTES_MAX}"] if count > ROUTES_MAX else []


SUMMARY_MAX = 4


def _summary_reasons(raw: dict[str, object]) -> list[str]:
    summary = raw.get("summary")
    if not isinstance(summary, list):
        return []
    named = cast("list[object]", summary)
    types: dict[object, object] = {f.get("name"): f.get("type", "string") for f in declared_fields(raw)}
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


def _time_reasons(raw: dict[str, object]) -> list[str]:
    time = raw.get("time")
    named: list[object] = [time] if isinstance(time, str) else cast("list[object]", time) if isinstance(time, list) else []
    types: dict[object, object] = {f.get("name"): f.get("type") for f in declared_fields(raw)}
    reasons: list[str] = []
    for name in named:
        if name not in types:
            reasons.append(f"time:{name!r} is not a field of this kind")
        elif types[name] != "datetime":
            reasons.append(f"time:{name!r} is {types[name]!r}, but a domain time must be a datetime field")
    return reasons


def _unique_reasons(raw: dict[str, object]) -> list[str]:
    unique = raw.get("unique")
    if not isinstance(unique, list):
        return []
    names = {f.get("name") for f in declared_fields(raw)}
    members = [m for entry in cast("list[object]", unique) for m in (cast("list[object]", entry) if isinstance(entry, list) else [entry])]
    return [f"unique:{name!r} is not a field of this kind" for name in members if name not in names]


def _exactly_one_reasons(raw: dict[str, object]) -> list[str]:
    rules = raw.get("exactly_one")
    if not isinstance(rules, list):
        return []
    names = {f.get("name") for f in declared_fields(raw)}
    reasons: list[str] = []
    for i, item in enumerate(cast("list[object]", rules)):
        listed = cast("dict[str, object]", item).get("fields") if isinstance(item, dict) else None
        if isinstance(listed, list):
            reasons.extend(f"exactly_one.{i}:{n!r} is not a field of this kind" for n in cast("list[object]", listed) if n not in names)
    return reasons


def _field_set_rule_reasons(raw: dict[str, object], key: str) -> list[str]:
    rules = raw.get(key)
    if not isinstance(rules, list):
        return []
    names = {f.get("name") for f in declared_fields(raw)}
    reasons: list[str] = []
    for i, item in enumerate(cast("list[object]", rules)):
        listed = cast("dict[str, object]", item).get("fields") if isinstance(item, dict) else None
        if isinstance(listed, list):
            reasons.extend(f"{key}.{i}:{n!r} is not a field of this kind" for n in cast("list[object]", listed) if n not in names)
    return reasons


def _anchors_reasons(raw: dict[str, object]) -> list[str]:
    listed = raw.get("anchors")
    if not isinstance(listed, list):
        return []
    names = {f.get("name") for f in declared_fields(raw)}
    return [f"anchors:{n!r} is not a field of this kind" for n in cast("list[object]", listed) if n not in names]


def _condition_reasons(raw: dict[str, object]) -> list[str]:
    conditions = raw.get("conditions")
    if not isinstance(conditions, list):
        return []
    names = {f.get("name") for f in declared_fields(raw)}
    reasons: list[str] = []
    for i, item in enumerate(cast("list[object]", conditions)):
        if not isinstance(item, dict):
            continue
        rule = cast("dict[str, object]", item)
        named: list[str] = []
        for key in ("when", "disallow"):
            if isinstance(held := rule.get(key), dict):
                named.extend(cast("dict[str, object]", held))
        for key in ("require", "require_one_of", "warn"):
            if isinstance(held := rule.get(key), list):
                named.extend(str(n) for n in cast("list[object]", held))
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
    if not isinstance(fields, list):
        return []
    reasons: list[str] = []
    for i, item in enumerate(cast("list[object]", fields)):
        if not isinstance(item, dict):
            continue
        field = cast("dict[str, object]", item)
        token = field.get("type", "string")
        if isinstance(token, str) and (error := type_token_error(token)):
            reasons.append(f"{path}.{i}.type:{error}")
        parsed = parse_field_type(token) if isinstance(token, str) else None
        enum = field.get("enum")
        values: list[object] = list(
            (parsed.enum_order if parsed else None) or (cast("list[object]", enum) if isinstance(enum, list) else [])
        )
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


def _key_reasons(raw: dict[str, object]) -> list[str]:
    key = raw.get("key")
    if raw.get("storage") != "inline" or not isinstance(key, str):
        return []
    names = {f.get("name") for f in declared_fields(raw)}
    if key in names:
        return []
    return [f"key:{key!r} is not a field of {raw.get('name')!r} — the key titles each item, so it must be one"]


def _id_reasons(raw: dict[str, object]) -> list[str]:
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
    kind = cast("dict[str, object]", spec).get("type")
    names = set(fp.placeholders(pattern))
    if kind in {"number", "date", "instant"} and "id" not in names:
        reasons.append(f"id.type:{kind} is written in the file name, and {pattern!r} has no {{id}}")
    if kind == "slug" and not {"id", "slug"} & names:
        reasons.append(f"id.type:slug is written in the file name, and {pattern!r} has neither {{slug}} nor {{id}}")
    return reasons


def _handle_reasons(raw: dict[str, object]) -> list[str]:
    handle = raw.get("handle")
    if not isinstance(handle, dict):
        return []
    declared = cast("dict[str, object]", handle)
    reasons: list[str] = []
    parents = raw.get("parents")
    if not isinstance(parents, list) or not parents:
        reasons.append("handle:numbered per parent, and this kind declares no `parents`")
    text = declared.get("format")
    if isinstance(text, str) and not re.search(r"\{n(?::\d+)?\}", text):
        reasons.append(f"handle.format:{text!r} has no {{n}} or {{n:04}} slot for the number")
    return reasons


RESERVED_FIELD_NAMES: frozenset[str] = frozenset({"body"})


VIRTUAL_TIME_FIELD = "when"


def _reserved_field_reasons(raw: dict[str, object]) -> list[str]:
    fields = raw.get("fields")
    if not isinstance(fields, list):
        return []
    reasons: list[str] = []
    inline = raw.get("storage") == "inline"
    for i, item in enumerate(cast("list[object]", fields)):
        name = item.get("name") if isinstance(item, dict) else None
        if isinstance(name, str) and name in RESERVED_FIELD_NAMES:
            reasons.append(f"fields.{i}.name:'{name}' is a reserved name — it is the entity's body, not a frontmatter field")
        elif name == VIRTUAL_TIME_FIELD and not inline:
            reasons.append(f"fields.{i}.name:'{name}' is reserved — `when` is every kind's domain time; list your field under `time:`")
        elif name == "unmatched_speakers":
            reasons.append(f"fields.{i}.name:'{name}' is reserved — computed from speaker labels without a person, never authored")
        elif isinstance(name, str) and name in SERVER_OWNED and not inline:
            reasons.append(f"fields.{i}.name:'{name}' is written by the server, never as a field — a kind cannot declare it")
    return reasons
