"""Field → JSON Schema compiler (jsonschema-field-validation Change 2, group 1)."""

from __future__ import annotations

import pytest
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
        FieldSpec(name="f", type="float"),
        FieldSpec(name="b", type="bool"),
        FieldSpec(name="d", type="datetime"),
        FieldSpec(name="t", type="list[string]"),
    )
    schema = field_schema(fields)
    props = schema["properties"]
    assert schema["type"] == "object"
    assert props["s"] == {"type": "string"}
    assert props["i"] == {"type": "integer"}
    assert props["f"] == {"type": "number"}
    assert props["b"] == {"type": "boolean"}
    assert props["d"] == {"type": "string", "format": "kay-time"}
    assert props["t"] == {"type": "array", "items": {"type": "string"}}


def test_required_flag_populates_required_array() -> None:
    fields = (FieldSpec(name="title", type="string", required=True), FieldSpec(name="note", type="string"))
    schema = field_schema(fields)
    assert schema["required"] == ["title"]


def test_enum_compiles_to_enum_constraint() -> None:
    fields = (FieldSpec(name="status", type="string", enum=("active", "parked", "done")),)
    schema = field_schema(fields)
    assert schema["properties"]["status"]["enum"] == ["active", "parked", "done"]


def test_allowed_type_tokens_are_the_supported_set() -> None:
    assert set(ALLOWED_TYPE_TOKENS) == {
        "string",
        "int",
        "float",
        "bool",
        "datetime",
        "list[string]",
        "object",
        "list[object]",
    }


def test_datetime_accepts_bare_date_and_timestamp_rejects_garbage() -> None:
    # Real-vault data uses bare ISO dates (e.g. adr `date: 2026-04-27`); full
    # timestamps must also pass. "banana" must fail. (Change 2 task 6.1.)
    v = _validator((FieldSpec(name="created", type="datetime"),))
    assert not list(v.iter_errors({"created": "2026-04-27"}))
    assert not list(v.iter_errors({"created": "2026-04-27T10:00:00Z"}))
    assert not list(v.iter_errors({"created": "2026-04-27T10:00:00"}))
    assert list(v.iter_errors({"created": "banana"}))
    assert list(v.iter_errors({"created": "2026-13-99"}))


def test_datetime_accepts_every_form_the_read_side_reads() -> None:
    # write-values-fit-their-field: a year or a month is a time to `find` and the
    # indexer, so a field holding one is not a wrong type; a number is.
    v = _validator((FieldSpec(name="created", type="datetime"),))
    for value in ("2026", "2026-07", "2026-07-09", "2026-07-09T10:00:00+02:00"):
        assert not list(v.iter_errors({"created": value})), value
    for value in ("2026-7", "July 2026", "2026-13", 12345):
        assert list(v.iter_errors({"created": value})), value


# --- nested objects (nested-field-validation) ---------------------------------

_STATEMENTS = (
    FieldSpec(
        name="statements",
        type="list[object]",
        fields=(
            FieldSpec(name="content", type="string", required=True),
            FieldSpec(name="link", type="string"),
            FieldSpec(name="evidence", type="list[string]"),
        ),
    ),
)


def test_nested_tokens_are_allowed() -> None:
    assert {"object", "list[object]"} <= ALLOWED_TYPE_TOKENS


def test_object_compiles_to_nested_schema() -> None:
    fields = (
        FieldSpec(
            name="contact",
            type="object",
            fields=(FieldSpec(name="email", type="string", required=True), FieldSpec(name="phone", type="string")),
        ),
    )
    schema = field_schema(fields)["properties"]["contact"]
    assert schema["type"] == "object"
    assert schema["properties"]["email"] == {"type": "string", "minLength": 1, "pattern": r"\S"}, "required means content"
    assert schema["required"] == ["email"]


def test_list_object_compiles_to_array_of_objects() -> None:
    schema = field_schema(_STATEMENTS)["properties"]["statements"]
    assert schema["type"] == "array"
    assert schema["items"]["type"] == "object"
    assert schema["items"]["required"] == ["content"]


def test_object_without_fields_is_open() -> None:
    schema = field_schema((FieldSpec(name="blob", type="object"),))["properties"]["blob"]
    assert schema == {"type": "object"}


@pytest.mark.parametrize(
    ("fields", "value"),
    [
        # Frontmatter carries id/type/title/tags etc. beyond declared fields.
        pytest.param(
            (FieldSpec(name="title", type="string"),),
            {"title": "X", "id": "137", "type": "project", "extra": 1},
            id="undeclared-properties-are-allowed",
        ),
        pytest.param(
            _STATEMENTS,
            {"statements": [{"content": "Robin's employer", "link": "[[Robin]]", "evidence": ["[[scan]]"]}]},
            id="wellformed-nested-value-validates-clean",
        ),
        pytest.param(
            (FieldSpec(name="contact", type="object", fields=(FieldSpec(name="email", type="string"),)),),
            {"contact": {"email": "a@b.c", "note": "extra"}},
            id="undeclared-subkey-passes",
        ),
    ],
)
def test_a_value_that_fits_validates_clean(fields: tuple[FieldSpec, ...], value: dict[str, object]) -> None:
    assert not list(_validator(fields).iter_errors(value))


def test_missing_required_subfield_flagged() -> None:
    v = _validator(_STATEMENTS)
    errs = list(v.iter_errors({"statements": [{"link": "[[x]]"}]}))
    assert errs and any("content" in e.message for e in errs)


def test_list_object_validates_each_element() -> None:
    v = _validator(_STATEMENTS)
    errs = list(v.iter_errors({"statements": [{"content": "ok"}, {"link": "[[x]]"}]}))
    assert errs and any(list(e.path)[:2] == ["statements", 1] for e in errs)


def test_max_length_compiles_to_a_length_limit_on_a_string_field() -> None:
    schema = field_schema((FieldSpec(name="description", type="string", max_length=200),))
    assert schema["properties"]["description"]["maxLength"] == 200
    validator = _validator((FieldSpec(name="description", type="string", max_length=3),))
    assert not list(validator.iter_errors({"description": "abc"}))
    assert [e.validator for e in validator.iter_errors({"description": "abcd"})] == ["maxLength"]


def test_enum_on_a_set_field_limits_each_member() -> None:
    fields = (FieldSpec(name="requires", type="set[string]", enum=("code", "files", "web")),)
    validator = _validator(fields)
    assert not list(validator.iter_errors({"requires": ["code", "web"]}))
    assert [list(e.path) for e in validator.iter_errors({"requires": ["code", "telepathy"]})] == [["requires", 1]]
