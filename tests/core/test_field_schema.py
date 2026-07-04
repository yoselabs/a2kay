"""Field → JSON Schema compiler (jsonschema-field-validation Change 2, group 1)."""

from __future__ import annotations

from jsonschema import Draft202012Validator

from a2kay.core.field_schema import (
    ALLOWED_TYPE_TOKENS,
    field_schema,
    format_checker,
)
from a2kay.core.schema import FieldSpec


def _validator(fields: tuple[FieldSpec, ...]) -> Draft202012Validator:
    return Draft202012Validator(field_schema(fields), format_checker=format_checker())


def test_type_tokens_map_to_json_schema() -> None:
    fields = (
        FieldSpec(name="s", type="string"),
        FieldSpec(name="i", type="int"),
        FieldSpec(name="b", type="bool"),
        FieldSpec(name="d", type="datetime"),
        FieldSpec(name="t", type="list[string]"),
    )
    schema = field_schema(fields)
    props = schema["properties"]
    assert schema["type"] == "object"
    assert props["s"] == {"type": "string"}
    assert props["i"] == {"type": "integer"}
    assert props["b"] == {"type": "boolean"}
    assert props["d"]["type"] == "string"
    assert props["d"]["anyOf"] == [{"format": "date"}, {"format": "date-time"}]
    assert props["t"] == {"type": "array", "items": {"type": "string"}}


def test_required_flag_populates_required_array() -> None:
    fields = (FieldSpec(name="title", type="string", required=True), FieldSpec(name="note", type="string"))
    schema = field_schema(fields)
    assert schema["required"] == ["title"]


def test_enum_compiles_to_enum_constraint() -> None:
    fields = (FieldSpec(name="status", type="string", enum=("active", "parked", "done")),)
    schema = field_schema(fields)
    assert schema["properties"]["status"]["enum"] == ["active", "parked", "done"]


def test_allowed_type_tokens_are_the_five_supported() -> None:
    assert set(ALLOWED_TYPE_TOKENS) == {"string", "int", "bool", "datetime", "list[string]"}


def test_datetime_accepts_bare_date_and_timestamp_rejects_garbage() -> None:
    # Real-vault data uses bare ISO dates (e.g. adr `date: 2026-04-27`); full
    # timestamps must also pass. "banana" must fail. (Change 2 task 6.1.)
    v = _validator((FieldSpec(name="created", type="datetime"),))
    assert not list(v.iter_errors({"created": "2026-04-27"}))
    assert not list(v.iter_errors({"created": "2026-04-27T10:00:00Z"}))
    assert not list(v.iter_errors({"created": "2026-04-27T10:00:00"}))
    assert list(v.iter_errors({"created": "banana"}))
    assert list(v.iter_errors({"created": "2026-13-99"}))


def test_undeclared_properties_are_allowed() -> None:
    # Frontmatter carries id/kind/title/tags etc. beyond declared fields.
    v = _validator((FieldSpec(name="title", type="string"),))
    assert not list(v.iter_errors({"title": "X", "id": "137", "kind": "project", "extra": 1}))
