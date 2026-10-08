"""Field type grammar: links, inline kinds, ordered enums, defaults (ADR 0038)."""

from __future__ import annotations

import pytest
from jsonschema import Draft202012Validator

from a2kay.core.field_schema import field_schema, format_checker, type_token_error
from a2kay.core.field_types import parse
from a2kay.core.schema import FieldSpec


@pytest.mark.parametrize(
    ("type_", "target", "is_list"),
    [
        ("link[company]", "company", False),
        ("link[any]", "any", False),
        ("list[link[artifact]]", "artifact", True),
        ("list[link[any]]", "any", True),
        ("string", None, False),
        ("list[string]", None, True),
    ],
)
def test_link_target_and_list(type_: str, target: str | None, is_list: bool) -> None:
    field = FieldSpec(name="f", type=type_)
    assert field.link_target == target
    assert field.is_list is is_list


@pytest.mark.parametrize(
    ("type_", "kind"),
    [
        ("list[statement]", "statement"),
        ("list[object]", None),
        ("list[string]", None),
        ("list[link[any]]", None),
        ("statement", None),  # an inline kind is only ever held in a list
    ],
)
def test_node_kind(type_: str, kind: str | None) -> None:
    assert FieldSpec(name="f", type=type_).node_kind == kind


def test_ordered_enum_lists_its_values_weakest_first() -> None:
    field = FieldSpec(name="strength", type="enum[asserted < corroborated < documented]")
    assert field.enum_order == ("asserted", "corroborated", "documented")
    assert field.allowed_values == ("asserted", "corroborated", "documented")


def test_plain_enum_still_constrains() -> None:
    field = FieldSpec(name="status", type="string", enum=("active", "done"))
    assert field.enum_order is None
    assert field.allowed_values == ("active", "done")


@pytest.mark.parametrize(
    "type_",
    [
        "string",
        "int",
        "bool",
        "datetime",
        "object",
        "list[string]",
        "list[object]",
        "link[any]",
        "list[link[x]]",
        "list[statement]",
        "enum[a < b]",
    ],
)
def test_well_formed_tokens_have_no_error(type_: str) -> None:
    assert type_token_error(type_) is None


@pytest.mark.parametrize("type_", ["flurb", "link[]", "list[]", "enum[a]", "enum[a < ]", "link[list[x]]", "list[list[string]]"])
def test_malformed_tokens_are_named(type_: str) -> None:
    assert type_token_error(type_) is not None


def _check(fields: tuple[FieldSpec, ...], value: dict[str, object]) -> list[str]:
    validator = Draft202012Validator(field_schema(fields), format_checker=format_checker())
    return [e.message for e in validator.iter_errors(value)]


def test_link_fields_hold_strings() -> None:
    fields = (FieldSpec(name="employer", type="list[link[company]]"), FieldSpec(name="owner", type="link[any]"))
    assert _check(fields, {"employer": ["[[acme]]"], "owner": "[[robin-vale]]"}) == []
    assert _check(fields, {"employer": "[[acme]]"})  # a list field needs a list


def test_ordered_enum_rejects_non_members() -> None:
    fields = (FieldSpec(name="strength", type="enum[asserted < corroborated < documented]"),)
    assert _check(fields, {"strength": "documented"}) == []
    assert _check(fields, {"strength": "strong"})


def test_expanded_inline_field_validates_each_item() -> None:
    field = FieldSpec(
        name="statements",
        type="list[statement]",
        fields=(FieldSpec(name="content", required=True), FieldSpec(name="evidence", type="list[link[any]]")),
    )
    assert _check((field,), {"statements": [{"content": "Robin works at Acme"}]}) == []
    assert _check((field,), {"statements": [{"evidence": ["[[acme-contract]]"]}]})


def test_default_is_written_but_the_expansion_is_not() -> None:
    field = FieldSpec(
        name="statements",
        type="list[statement]",
        fields=(FieldSpec(name="content", required=True),),
        item_key="content",
    )
    dumped = field.model_dump(mode="json")
    assert "fields" not in dumped
    assert "item_key" not in dumped
    strength = FieldSpec(name="strength", type="enum[asserted < documented]", default="documented")
    assert strength.model_dump(mode="json")["default"] == "documented"


@pytest.mark.parametrize(
    ("type_", "is_set"),
    [("set[string]", True), ("set[link[claim]]", True), ("set[employment]", True), ("list[link[claim]]", False), ("string", False)],
)
def test_a_set_is_a_list_that_says_so(type_: str, is_set: bool) -> None:
    parsed = parse(type_)
    assert parsed is not None
    assert parsed.is_set is is_set
    assert parsed.is_list is (type_ != "string")


def test_a_set_of_objects_is_not_a_type() -> None:
    assert parse("set[object]") is None
