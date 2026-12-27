"""What an entity write sends, from what it was given and what is held (`core/writes/write_plan.py`).

Pure tables over a kind built by hand. The verbs that hand the plan to the store are checked
by the scenarios in `tests/usecases/entities/` and by `tests/routers/entity/test_entity_router.py`.
"""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from a2kay.core.schema import EntityType, FieldSpec, IdSpec
from a2kay.core.typed_errors import InvalidArgumentError
from a2kay.core.uri import resolution_key
from a2kay.core.writes.write_plan import create_fields, members, own_keys, plan_update, without_nulls

_NOW = datetime(2026, 10, 1, 9, 0, tzinfo=UTC)

_NOTE = EntityType(
    id=IdSpec(type="slug"),
    name="note",
    file_pattern="Notes/{slug}.md",
    shape="leaf",
    fields=(
        FieldSpec(name="title"),
        FieldSpec(name="status", default="open"),
        FieldSpec(name="tags", type="set[string]"),
        FieldSpec(name="aliases", type="set[string]"),
        FieldSpec(name="relationship", type="object", fields=(FieldSpec(name="influences", type="set[string]"), FieldSpec(name="trust"))),
    ),
)
_INBOX = EntityType(
    id=IdSpec(type="slug"),
    name="inbox",
    file_pattern="Inbox/{slug}.md",
    shape="leaf",
    fields=(FieldSpec(name="title"), FieldSpec(name="arrived_at")),
)
_KINDS = ("note", "inbox")


@pytest.mark.parametrize(
    ("kind", "given", "expected"),
    [
        pytest.param(_NOTE, {"status": "done"}, {"title": "Acme", "status": "done"}, id="title_then_what_was_given"),
        pytest.param(_INBOX, {}, {"title": "Acme", "arrived_at": "2026-10-01T09:00:00Z"}, id="an_inbox_arrives_when_created"),
        pytest.param(
            _INBOX,
            {"arrived_at": "2020-01-01T00:00:00Z"},
            {"title": "Acme", "arrived_at": "2020-01-01T00:00:00Z"},
            id="a_given_arrival_is_kept",
        ),
    ],
)
def test_create_fields(kind: EntityType, given: dict[str, object], expected: dict[str, object]) -> None:
    sent = create_fields(kind, "Acme", given, now=_NOW)
    assert sent == expected
    assert list(sent) == list(expected)


_HELD = {"title": "Acme", "tags": ["a", "b"], "relationship": {"trust": "high", "influences": ["robin"]}}


@pytest.mark.parametrize(
    ("given", "linked", "sent", "changed"),
    [
        pytest.param({"status": "open"}, (), {}, {}, id="a_default_sent_back_is_no_write"),
        pytest.param({"status": "done"}, (), {"status": "done"}, {"status": "done"}, id="a_new_value_is_sent_and_checked"),
        pytest.param({"title": "Acme"}, (), {"title": "Acme"}, {}, id="a_value_as_held_is_sent_not_checked"),
        pytest.param({"status": None}, (), {"status": None}, {}, id="a_null_removes_and_is_not_checked"),
        pytest.param({"tags": ["b", "a"]}, (), {}, {}, id="a_set_sent_back_as_held_is_dropped"),
        pytest.param({"relationship": {"influences": ["robin"]}}, (), {}, {}, id="a_nested_set_sent_back_is_dropped"),
        pytest.param(
            {"relationship": {"trust": None, "influences": ["robin"]}},
            (),
            {"relationship": {"trust": None}},
            {"relationship": {}},
            id="an_object_keeps_what_is_not_a_set",
        ),
        pytest.param(
            {"title": "Acme Ltd"},
            ("Acme",),
            {"title": "Acme Ltd", "aliases": ["Acme"]},
            {"title": "Acme Ltd", "aliases": ["Acme"]},
            id="a_rename_keeps_a_linked_old_title",
        ),
        pytest.param({"title": "Acme Ltd"}, (), {"title": "Acme Ltd"}, {"title": "Acme Ltd"}, id="a_rename_nothing_links_to_adds_no_alias"),
        pytest.param({"title": " Acme "}, ("Acme",), {"title": " Acme "}, {"title": " Acme "}, id="the_same_key_is_no_rename"),
    ],
)
def test_plan_update(given: dict[str, object], linked: tuple[str, ...], sent: dict[str, object], changed: dict[str, object]) -> None:
    plan = plan_update(_NOTE, _HELD, given, _KINDS, linked_names={resolution_key(n) for n in linked})
    assert (plan.sent, plan.changed) == (sent, changed)


def test_a_rename_keeps_no_second_copy_of_an_old_title_already_an_alias() -> None:
    plan = plan_update(_NOTE, {**_HELD, "aliases": ["H-42", "Acme"]}, {"title": "Acme Ltd"}, _KINDS, linked_names={"Acme"})
    assert plan.sent == {"title": "Acme Ltd"}


@pytest.mark.parametrize(
    ("given", "field"),
    [
        pytest.param({"tags": ["c"]}, "tags", id="a_set_in_fields"),
        pytest.param({"tags": ["a"]}, "tags", id="a_set_missing_a_member"),
        pytest.param({"relationship": {"influences": ["sam"]}}, "relationship.influences", id="a_set_inside_an_object"),
    ],
)
def test_plan_update_refuses_a_set_in_fields(given: dict[str, object], field: str) -> None:
    with pytest.raises(InvalidArgumentError) as caught:
        plan_update(_NOTE, _HELD, given, _KINDS)
    assert caught.value.details == {"argument": "fields", "field": field}
    assert "add" in (caught.value.hint or "")
    assert "remove" in (caught.value.hint or "")


@pytest.mark.parametrize(
    ("fields", "doc", "expected"),
    [
        pytest.param(_HELD, {"tags": ["c"]}, {"tags": ["a", "b"]}, id="a_set_lists_its_members"),
        pytest.param({}, {"tags": ["c"]}, {"tags": []}, id="an_emptied_set"),
        pytest.param(_HELD, {"relationship": {"influences": ["x"]}}, {"relationship.influences": ["robin"]}, id="a_nested_set_by_path"),
        pytest.param(_HELD, {"status": "x", "nope": "y"}, {}, id="not_a_set"),
    ],
)
def test_members(fields: dict[str, object], doc: dict[str, object], expected: dict[str, list[str]]) -> None:
    assert members(_NOTE.fields, fields, doc, _KINDS) == expected


@pytest.mark.parametrize(
    ("id_", "fields", "expected"),
    [
        pytest.param(None, {"title": "Acme"}, {"Acme"}, id="its_title"),
        pytest.param("007", {"title": "Acme", "aliases": ["H-42"]}, {"Acme", "H-42", "7", "note/7"}, id="title_aliases_and_ref"),
        pytest.param(None, {}, set(), id="nothing"),
    ],
)
def test_own_keys(id_: str | None, fields: dict[str, object], expected: set[str]) -> None:
    assert own_keys("note", id_, fields) == expected


def test_without_nulls_drops_them_at_every_depth() -> None:
    assert without_nulls({"a": None, "b": 1, "c": {"d": None, "e": 0}}) == {"b": 1, "c": {"e": 0}}
