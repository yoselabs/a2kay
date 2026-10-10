"""``ValidationService.validate_input`` and the suggestion helper (write-values-fit-their-field).

The router scenarios live in ``tests/routers/test_write_values_fit.py``; these pin the
check's own edges: what it judges, what it leaves to other checks, and what it says.
"""

from __future__ import annotations

from typing import Any

import pytest

from a2kay.core.field_schema import TIME_FORMS
from a2kay.core.schema import EntityType, FieldSpec
from a2kay.services.suggest import closest
from a2kay.services.validation import ValidationService

_ITEM = FieldSpec(
    name="statements",
    type="list[statement]",
    fields=(
        FieldSpec(name="content", required=True),
        FieldSpec(name="weight", type="int"),
        FieldSpec(name="evidence", type="list[link[any]]"),
    ),
)

_GADGET = EntityType(
    name="gadget",
    file_pattern="Gadgets/{slug}.md",
    shape="leaf",
    when_to_use="A thing with a field of every type.",
    fields=(
        FieldSpec(name="title", required=True),
        FieldSpec(name="count", type="int"),
        FieldSpec(name="born", type="datetime"),
        FieldSpec(name="status", enum=("on", "off")),
        FieldSpec(name="owner", type="link[any]"),
        FieldSpec(name="parts", type="list[link[any]]"),
        _ITEM,
    ),
)


def _check(**fields: object) -> list[tuple[str, str | None, str]]:
    findings = ValidationService({"gadget": _GADGET}).validate_input("gadget", fields)
    return [(f.check, f.field, str((f.facts or {}).get("expected"))) for f in findings]


@pytest.mark.parametrize(
    ("fields", "expected"),
    [
        pytest.param(
            {"title": "Widget", "count": 3, "born": "2026-07", "status": "on", "owner": "Acme", "parts": ["a"]},
            [],
            id="well_typed_values_pass",
        ),
        pytest.param({"born": 2026}, [("wrong_type", "born", f"a time: {TIME_FORMS}")], id="a_wrong_type_names_the_field_and_its_form"),
        pytest.param({"count": None, "status": "maybe", "mood": 7}, [], id="null_an_enum_and_an_unknown_key_are_left_to_other_checks"),
        pytest.param(
            {"statements": [{"content": "ok", "weight": "heavy", "evidence": [7]}]},
            [("wrong_type", "statements", "an integer")],
            id="an_inline_items_sub_field_is_checked_and_its_links_are_not",
        ),
        pytest.param({"statements": [{"weight": 2}]}, [], id="a_missing_required_sub_field_is_not_a_wrong_type"),
    ],
)
def test_a_value_is_judged_against_its_fields_type(fields: dict[str, Any], expected: list[tuple[str, str | None, str]]) -> None:
    assert _check(**fields) == expected


def test_a_link_is_judged_by_shape_only() -> None:
    assert _check(owner=["a", "b"], parts="a") == [
        ("wrong_type", "owner", "one link (type/id or a name)"),
        ("wrong_type", "parts", "a list of links (type/id or names)"),
    ]
    assert _check(owner={"ref": None, "title": "Acme"}, parts=[{"ref": "gadget/x"}]) == []


def test_an_unknown_kind_checks_nothing() -> None:
    assert ValidationService({}).validate_input("widget", {"count": "x"}) == []


def test_closest_ranks_and_cuts_off() -> None:
    choices = {"a": "decision/188", "b": "decision/18", "c": "project/7"}
    assert [key for key, _ in closest("decision/1888", choices)] == ["a", "b"]
    assert closest("", choices) == []
    assert closest("zzz", choices) == []
