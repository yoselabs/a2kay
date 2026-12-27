"""Field type grammar: links, inline kinds, ordered enums, defaults (ADR 0038)."""

from __future__ import annotations

import pytest
from jsonschema import Draft202012Validator

from a2kay.core.schema import FieldSpec
from a2kay.core.schema.field_schema import field_schema, format_checker, type_token_error
from a2kay.core.schema.field_types import parse


@pytest.mark.parametrize(
    ("type_", "target", "is_list"),
    [
        ("link[org]", "org", False),
        ("link[any]", "any", False),
        ("list[link[doc]]", "doc", True),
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


@pytest.mark.parametrize(
    ("field", "order", "allowed"),
    [
        pytest.param(
            FieldSpec(name="strength", type="enum[asserted < corroborated < documented]"),
            ("asserted", "corroborated", "documented"),
            ("asserted", "corroborated", "documented"),
            id="ordered-enum-lists-its-values-weakest-first",
        ),
        pytest.param(
            FieldSpec(name="status", type="string", enum=("active", "done")),
            None,
            ("active", "done"),
            id="plain-enum-still-constrains",
        ),
    ],
)
def test_an_enum_constrains_and_may_order(field: FieldSpec, order: tuple[str, ...] | None, allowed: tuple[str, ...]) -> None:
    assert field.enum_order == order
    assert field.allowed_values == allowed


@pytest.mark.parametrize(
    "type_",
    [
        "string",
        "int",
        "float",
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


@pytest.mark.parametrize(
    ("fields", "good", "bad"),
    [
        pytest.param(
            (FieldSpec(name="employer", type="list[link[org]]"), FieldSpec(name="owner", type="link[any]")),
            {"employer": ["[[acme]]"], "owner": "[[robin-vale]]"},
            {"employer": "[[acme]]"},  # a list field needs a list
            id="link-fields-hold-strings",
        ),
        pytest.param(
            (FieldSpec(name="strength", type="enum[asserted < corroborated < documented]"),),
            {"strength": "documented"},
            {"strength": "strong"},
            id="ordered-enum-rejects-non-members",
        ),
        pytest.param(
            (
                FieldSpec(
                    name="statements",
                    type="list[statement]",
                    fields=(FieldSpec(name="content", required=True), FieldSpec(name="evidence", type="list[link[any]]")),
                ),
            ),
            {"statements": [{"content": "Robin works at Acme"}]},
            {"statements": [{"evidence": ["[[acme-contract]]"]}]},
            id="expanded-inline-field-validates-each-item",
        ),
    ],
)
def test_a_field_accepts_its_shape_and_refuses_another(
    fields: tuple[FieldSpec, ...], good: dict[str, object], bad: dict[str, object]
) -> None:
    assert _check(fields, good) == []
    assert _check(fields, bad)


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
    [
        ("set[string]", True),
        ("set[link[assessment]]", True),
        ("set[employment]", True),
        ("list[link[assessment]]", False),
        ("string", False),
    ],
)
def test_a_set_is_a_list_that_says_so(type_: str, is_set: bool) -> None:
    parsed = parse(type_)
    assert parsed is not None
    assert parsed.is_set is is_set
    assert parsed.is_list is (type_ != "string")


def test_a_set_of_objects_is_not_a_type() -> None:
    assert parse("set[object]") is None
