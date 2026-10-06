"""``ValidationService.validate_input`` and the suggestion helper (write-values-fit-their-field).

The router scenarios live in ``tests/routers/test_write_values_fit.py``; these pin the
check's own edges: what it judges, what it leaves to other checks, and what it says.
"""

from __future__ import annotations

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


def test_well_typed_values_pass() -> None:
    assert _check(title="Widget", count=3, born="2026-07", status="on", owner="Acme", parts=["a"]) == []


def test_a_wrong_type_names_the_field_and_its_form() -> None:
    assert _check(born=2026) == [("wrong_type", "born", f"a time: {TIME_FORMS}")]


def test_null_an_enum_and_an_unknown_key_are_left_to_other_checks() -> None:
    assert _check(count=None, status="maybe", mood=7) == []


def test_a_link_is_judged_by_shape_only() -> None:
    assert _check(owner=["a", "b"], parts="a") == [
        ("wrong_type", "owner", "one link (type/id or a name)"),
        ("wrong_type", "parts", "a list of links (type/id or names)"),
    ]
    assert _check(owner={"ref": None, "title": "Acme"}, parts=[{"ref": "gadget/x"}]) == []


def test_an_inline_items_sub_field_is_checked_and_its_links_are_not() -> None:
    assert _check(statements=[{"content": "ok", "weight": "heavy", "evidence": [7]}]) == [("wrong_type", "statements", "an integer")]


def test_a_missing_required_sub_field_is_not_a_wrong_type() -> None:
    assert _check(statements=[{"weight": 2}]) == []


def test_an_unknown_kind_checks_nothing() -> None:
    assert ValidationService({}).validate_input("widget", {"count": "x"}) == []


def test_closest_ranks_and_cuts_off() -> None:
    choices = {"a": "decision/188", "b": "decision/18", "c": "project/7"}
    assert [key for key, _ in closest("decision/1888", choices)] == ["a", "b"]
    assert closest("", choices) == []
    assert closest("zzz", choices) == []
