"""A batch create's plan (ADR 0061), and an update or delete batch's (ADR 0070): defaults merged per item, names bound, the order."""

from __future__ import annotations

from typing import Literal

import pytest

from a2kay.core.typed_errors import InvalidArgumentError
from a2kay.routers.entity_batch import MAX_ITEMS, bind, order, plan, plan_each
from a2kay.wire.models import CreateBatchResult, CreateResult, ItemRefusal

_FIELDS = {"observation": frozenset({"date", "derived_from", "attributed_to"}), "source": frozenset({"date", "derived_from"})}


def _declared(kind: str) -> frozenset[str] | None:
    return _FIELDS.get(kind)


@pytest.mark.parametrize(
    ("items", "defaults", "argument"),
    [
        ([], None, "items"),
        ([{"type": "source", "title": f"S{i}"} for i in range(MAX_ITEMS + 1)], None, "items"),
        ([{"type": "source", "title": "A", "ref_as": "s"}, {"type": "source", "title": "B", "ref_as": "s"}], None, "items[1].ref_as"),
        ([{"type": "source", "title": "A", "ref_as": "1st"}], None, "items[0].ref_as"),
        ([{"type": "source", "title": "A"}], {"fields": {"attributed_to": ["person/robin"]}}, "fields"),
    ],
    ids=["no items", "too many", "a name twice", "not a name", "a shared field no kind takes"],
)
def test_a_call_wide_fault_refuses_the_whole_call(items: list[object], defaults: dict[str, object] | None, argument: str) -> None:
    with pytest.raises(InvalidArgumentError) as refused:
        plan(items, defaults, _declared)
    assert refused.value.details["argument"] == argument


@pytest.mark.parametrize(
    ("item", "message"),
    [
        ({"title": "A"}, "has no type"),
        ({"type": "source"}, "items[0].title field required"),
        ({"type": "source", "title": "A", "shelf": "x.md"}, "items[0].shelf is not an argument an item takes"),
        ({"type": "source", "title": "A", "attach": {"name": "x"}}, "items[0].attach.local_file field required"),
        ({"type": "source", "title": "A", "parent": "$nobody"}, "$nobody, which no item is given"),
    ],
    ids=["no type", "no title", "an unknown argument", "an attach without a file", "an unknown name"],
)
def test_a_fault_in_one_item_refuses_that_item(item: dict[str, object], message: str) -> None:
    (step,) = plan([item], None, _declared)
    assert step.refusal is not None
    assert message in str(step.refusal)


def test_an_items_own_values_win_and_null_drops_a_default() -> None:
    defaults = {"type": "observation", "parent": "project/7", "fields": {"date": "2026-10-09", "attributed_to": ["person/robin"]}}
    items = [{"title": "A", "parent": None, "fields": {"date": "2026-10-10", "attributed_to": None}}, {"type": "source", "title": "B"}]
    first, second = plan(items, defaults, _declared)
    assert (first.create["parent"], first.create["fields"]) == (None, {"date": "2026-10-10"})
    # A default field goes only to the kinds that take it.
    assert (second.create["type_"], second.create["parent"], second.create["fields"]) == ("source", "project/7", {"date": "2026-10-09"})


def test_a_default_that_names_the_item_itself_is_left_off_it() -> None:
    defaults = {"type": "observation", "fields": {"derived_from": ["$s"]}}
    source, claim = plan([{"type": "source", "title": "S", "ref_as": "s"}, {"title": "C"}], defaults, _declared)
    assert (source.create["fields"], source.needs) == ({}, ())
    assert (claim.create["fields"], claim.needs) == ({"derived_from": ["$s"]}, ("s",))


def test_the_order_puts_a_named_item_first_and_refuses_a_loop() -> None:
    items = [
        {"type": "source", "title": "A", "fields": {"derived_from": ["$b"]}},
        {"type": "source", "title": "B", "ref_as": "b"},
        {"type": "source", "title": "C", "ref_as": "c", "fields": {"derived_from": ["$d"]}},
        {"type": "source", "title": "D", "ref_as": "d", "fields": {"derived_from": ["$c"]}},
    ]
    sequence, looped = order(plan(items, None, _declared))
    assert sequence == [1, 0]
    assert sorted(looped) == [2, 3]
    assert looped[2].code == "dependency_failed"


@pytest.mark.parametrize(
    ("value", "bound"),
    [
        ("$s", "source/quay"),
        ("[[$s]] and [[$s|the survey]]", "[[source/quay]] and [[source/quay|the survey]]"),
        (["$s", {"to": "$s"}], ["source/quay", {"to": "source/quay"}]),
        ("costs $5 or $s each", "costs $5 or $s each"),
        (3, 3),
    ],
    ids=["whole", "links", "nested", "inside text", "not text"],
)
def test_bind_puts_the_ref_in_place_of_its_name(value: object, bound: object) -> None:
    assert bind(value, {"s": "source/quay"}) == bound


def _made(ref: str, *warnings: str) -> CreateResult:
    return CreateResult(ref=ref, version="v1", warnings=list(warnings))


_COLD = "novelty_unchecked: search index not built"
_REFUSED = ItemRefusal(code="invalid_argument", message="no")


@pytest.mark.parametrize(
    ("results", "call", "items"),
    [
        ([_made("note/a", _COLD), _made("note/b", _COLD)], [_COLD], [[], []]),
        ([_made("note/a", _COLD, "dup: x"), _made("note/b", _COLD)], [_COLD], [["dup: x"], []]),
        ([_made("note/a", _COLD), _made("note/b")], [], [[_COLD], []]),
        ([_made("note/a", _COLD)], [], [[_COLD]]),
        ([_made("note/a", _COLD), _REFUSED, _made("note/b", _COLD)], [_COLD], [[], None, []]),
        ([_made("note/a")], [], [[]]),
    ],
    ids=["every item", "one is the item's own", "not every item", "a single item", "a refused item is no item", "none"],
)
def test_a_warning_every_written_item_earned_is_said_once_at_the_call(
    results: list[CreateResult | ItemRefusal], call: list[str], items: list[list[str] | None]
) -> None:
    batch = CreateBatchResult.hoisting(results)

    assert batch.warnings == call
    assert [r.warnings if isinstance(r, CreateResult) else None for r in batch.results] == items


@pytest.mark.parametrize("verb", ["update", "delete"])
@pytest.mark.parametrize(
    ("items", "defaults", "argument"),
    [
        ([], {}, "items"),
        ([{"ref": f"note/{i}"} for i in range(MAX_ITEMS + 1)], {}, "items"),
        ([{"ref": "note/1"}], {"ref": "note/2"}, "ref"),
        ([{"ref": "note/1"}], {"version": "v1"}, "version"),
        ([{"ref": "note/1"}], {"colour": "red"}, "colour"),
    ],
    ids=["no items", "too many", "a single ref", "a shared version", "an argument no item takes"],
)
def test_a_fault_in_the_call_refuses_the_whole_each_batch(
    verb: Literal["update", "delete"], items: list[object], defaults: dict[str, object], argument: str
) -> None:
    with pytest.raises(InvalidArgumentError) as refused:
        plan_each(verb, items, defaults)
    assert refused.value.details["argument"] == argument


@pytest.mark.parametrize(
    ("item", "message"),
    [
        ("note/1", "items[0] is not an object"),
        ({"fields": {"a": 1}}, "items[0] has no ref"),
        ({"ref": "note/1", "colour": "red"}, "items[0].colour is not an argument an item takes"),
        ({"ref": "note/1", "edits": [{"old_string": "a"}]}, "items[0].edits.0.new_string field required"),
    ],
    ids=["not an object", "no ref", "an unknown argument", "a malformed edit"],
)
def test_a_fault_in_one_item_refuses_that_each_batch_item(item: object, message: str) -> None:
    (only,) = plan_each("update", [item], {})
    assert only.refusal is not None
    assert message in str(only.refusal)


def test_an_each_batch_items_own_values_win_over_the_calls() -> None:
    items = [{"ref": "note/1"}, {"ref": "note/2", "fields": {"a": 2}, "force": False}]
    first, second = plan_each("update", items, {"fields": {"a": 1}, "force": True})
    assert first.args == {"ref": "note/1", "fields": {"a": 1}, "force": True}
    assert second.args == {"ref": "note/2", "fields": {"a": 2}, "force": False}


def test_a_delete_item_takes_only_a_ref_a_version_and_force() -> None:
    (only,) = plan_each("delete", [{"ref": "note/1", "fields": {"a": 1}}], {})
    assert only.refusal is not None
    assert "fields" in str(only.refusal)


@pytest.mark.parametrize("key", ["url", "date", "shelf"])
def test_an_item_naming_a_kinds_own_field_is_told_it_goes_in_fields(key: str) -> None:
    """a2kay-ef42: the refusal's hint ends with where such a key goes."""
    (step,) = plan([{"type": "source", "title": "A", key: "x"}], None, _declared)
    assert step.refusal is not None
    assert "goes in `fields`" in str(step.refusal.hint)
