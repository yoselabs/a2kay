"""``wrong_type`` for the values a verb write sends, judged against the shape the field declares."""

from __future__ import annotations

from typing import TYPE_CHECKING, cast

from a2kay.core.link import Link
from a2kay.core.schema.field_schema import TIME_FORMS
from a2kay.core.schema.field_types import parse as parse_field_type
from a2kay.services.findings import Finding

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping, Sequence

    from jsonschema.exceptions import ValidationError as JSONSchemaError
    from jsonschema.protocols import Validator

    from a2kay.core.schema import EntityType, FieldSpec

from a2kay.services.validation.field_checks import jsonschema_instance

#: A JSON Schema type, in the words a refusal uses.
_TYPE_WORDS: dict[str, str] = {
    "string": "text",
    "integer": "an integer",
    "number": "a number",
    "boolean": "true or false",
    "array": "a list",
    "object": "a mapping",
}


_SCALAR_WORDS: dict[str, str] = {
    "string": "text",
    "int": "an integer",
    "float": "a number",
    "bool": "true or false",
    "datetime": f"a time: {TIME_FORMS}",
    "object": "a mapping",
}


def _expected(spec: FieldSpec) -> str:
    """The form ``spec``'s field takes, as a refusal names it."""
    if spec.link_target is not None:
        return "a list of links (type/id or names)" if spec.is_list else "one link (type/id or a name)"
    if spec.node_kind is not None:
        return f"a list of {spec.node_kind} items, each a mapping"
    if spec.enum_order is not None:
        return "one of " + ", ".join(spec.enum_order)
    parsed = parse_field_type(spec.type)
    scalar = parsed.scalar if parsed is not None and parsed.scalar is not None else "string"
    if spec.is_list:
        return "a list of mappings" if scalar == "object" else "a list of text"
    return _SCALAR_WORDS[scalar]


def _expected_nested(err: JSONSchemaError) -> str:
    """The form a value inside a list or a mapping takes, from the rule it broke."""
    if err.validator == "format":
        return f"a time: {TIME_FORMS}"
    wanted = err.validator_value
    if isinstance(wanted, str):
        return _TYPE_WORDS.get(wanted, wanted)
    return err.message


def _spec_at(specs: Sequence[FieldSpec], path: Sequence[object]) -> FieldSpec | None:
    """The field a JSON Schema error path ends in; list positions are skipped."""
    found: FieldSpec | None = None
    current: Sequence[FieldSpec] = specs
    for part in path:
        if isinstance(part, int):
            continue
        found = next((f for f in current if f.name == part), None)
        if found is None:
            return None
        current = found.fields or ()
    return found


def check_input(
    validator_for: Callable[[Sequence[FieldSpec]], Validator], schema: EntityType, fields: Mapping[str, object]
) -> list[Finding]:
    """``wrong_type`` for each value ``fields`` holds that does not fit its declared field.

    Only the shape a type declares is judged here: a link's target is the link rules', an
    enum's set and a required field's content are ``validate_entity``'s.
    """
    declared = {f.name: f for f in schema.fields}
    out: list[Finding] = []
    checked: list[FieldSpec] = []
    for name, value in fields.items():
        spec = declared.get(name)
        if spec is None or value is None:
            continue
        if spec.link_target is None:
            checked.append(spec.model_copy(update={"required": False}))
        elif spec.is_list != isinstance(value, list):
            expected = _expected(spec)
            out.append(Finding("wrong_type", f"{name}: {_shown(value)} is not {expected}", field=name, facts={"expected": expected}))
    if not checked:
        return out
    normalized = jsonschema_instance({f.name: fields[f.name] for f in checked})
    seen: set[str] = set()
    errors: list[JSONSchemaError] = list(validator_for(checked).iter_errors(normalized))
    for err in sorted(errors, key=lambda e: [str(p) for p in cast("Sequence[object]", e.path)]):
        if not err.path or err.validator not in {"type", "format"}:
            continue
        at = _spec_at(schema.fields, list(err.path))
        if at is not None and at.link_target is not None:
            continue  # a link sub-field's value is `link_format`'s to judge
        where = ".".join(str(p) for p in err.path)
        if where in seen:
            continue
        seen.add(where)
        name = str(err.path[0])
        expected = _expected(declared[name]) if len(err.path) == 1 else _expected_nested(err)
        out.append(Finding("wrong_type", f"{where}: {_shown(err.instance)} is not {expected}", field=name, facts={"expected": expected}))
    return out


def _shown(value: object) -> str:
    """``value`` as a refusal quotes it: a link as it was written, anything else as its repr."""
    return repr(value.anchor) if isinstance(value, Link) else repr(value)
