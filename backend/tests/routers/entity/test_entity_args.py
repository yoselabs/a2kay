"""The entity writes' arguments, checked off the wire before any entity is read (`routers/entity_args.py`).

Each row is one call: what an agent sent, and the refusal or the plain values it becomes.
The verbs that compose these are checked by the scenarios in `tests/usecases/entities/`.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from a2kay.core.entity import SERVER_OWNED
from a2kay.core.schema import FieldSpec
from a2kay.core.typed_errors import A2KayError
from a2kay.routers.entity_args import body_change, create_args, patch_args
from a2kay.wire.models import Attach, BodyEdit
from tests._helpers import as_sent

if TYPE_CHECKING:
    from collections.abc import Callable

#: A double-escaped body: escape sequences and no real line break.
_CORRUPT = r"# Notes\n\nThe clause says \"retention\" applies.\n\nSee the appendix.\n"

_SPECS = (
    FieldSpec(name="status"),
    FieldSpec(name="tags", type="set[string]"),
    FieldSpec(name="relationship", type="object", fields=(FieldSpec(name="influences", type="set[string]"), FieldSpec(name="trust"))),
)


def _refusal(call: Callable[..., object], **kwargs: object) -> A2KayError:
    with pytest.raises(A2KayError) as caught:
        call(**kwargs)
    return caught.value


# --- create --------------------------------------------------------------------------


def _create(**over: object) -> dict[str, object]:
    return {"title": "Acme", "id_": None, "fields": None, "body": None, "attach": None, **over}


@pytest.mark.parametrize(
    ("over", "code", "details"),
    [
        *(
            pytest.param({"fields": {key: "x"}}, "server_owned_key", {"keys": [key]}, id=f"server_owned_{key}")
            for key in sorted(SERVER_OWNED)
        ),
        pytest.param({"fields": {"title": "Oops"}}, "invalid_argument", {"argument": "fields", "value": ["title"]}, id="title_in_fields"),
        pytest.param({"title": "first\nsecond"}, "invalid_argument", {"argument": "title", "value": "first\nsecond"}, id="title_newline"),
        pytest.param({"title": "first\rsecond"}, "invalid_argument", {"argument": "title", "value": "first\rsecond"}, id="title_return"),
        pytest.param({"body": _CORRUPT}, "double_escaped_body", {}, id="double_escaped_body"),
        pytest.param({"attach": [{"local_file": "a.txt"}]}, "invalid_argument", {"argument": "attach", "value": "list"}, id="attach_list"),
        pytest.param(
            {"body_file": [{"local_file": "a.md"}]}, "invalid_argument", {"argument": "body_file", "value": "list"}, id="body_file_list"
        ),
    ],
)
def test_create_args_refuses(over: dict[str, object], code: str, details: dict[str, object]) -> None:
    refusal = _refusal(create_args, **_create(**over))
    assert refusal.code == code
    assert refusal.details == details


@pytest.mark.parametrize(
    ("over", "supplied_id", "fields", "attach"),
    [
        pytest.param({}, None, {}, None, id="nothing_given"),
        pytest.param({"id_": ""}, None, {}, None, id="an_empty_id_is_absent"),
        pytest.param({"id_": "007"}, "7", {}, None, id="a_padded_id_is_canonical"),
        pytest.param({"fields": {"status": "open"}}, None, {"status": "open"}, None, id="fields_kept"),
        pytest.param(
            {"attach": {"local_file": "brief.txt"}}, None, {}, Attach(local_file="brief.txt"), id="an_attach_mapping_is_the_model"
        ),
    ],
)
def test_create_args(over: dict[str, object], supplied_id: str | None, fields: dict[str, object], attach: Attach | None) -> None:
    args = as_sent(create_args, **_create(**over))
    assert (args.supplied_id, args.fields, args.attach) == (supplied_id, fields, attach)


# --- update: the body ------------------------------------------------------------------


@pytest.mark.parametrize(
    ("body", "edits", "version", "code", "details"),
    [
        pytest.param(
            "New.\n", [BodyEdit(old_string="a", new_string="b")], "v", "invalid_argument", {"argument": "edits"}, id="edits_and_body"
        ),
        pytest.param(_CORRUPT, None, "v", "double_escaped_body", {}, id="double_escaped_body"),
        pytest.param(None, [{"old_string": "a", "new_string": _CORRUPT}], "v", "double_escaped_body", {}, id="double_escaped_edit"),
        pytest.param(
            "Lost the rest.\n",
            None,
            "v~part",
            "invalid_argument",
            {"argument": "body", "reason": "partial_read"},
            id="body_after_a_cut_read",
        ),
    ],
)
def test_body_change_refuses(body: str | None, edits: list[object] | None, version: str, code: str, details: dict[str, object]) -> None:
    refusal = _refusal(body_change, body=body, edits=edits, version=version)
    assert refusal.code == code
    assert refusal.details == details


@pytest.mark.parametrize(
    ("body", "edits", "version", "expected_edits", "part"),
    [
        pytest.param("Whole.\n", None, "v", None, False, id="a_body_after_a_whole_read"),
        pytest.param(None, None, "v~part", None, True, id="no_body_change_after_a_cut_read"),
        pytest.param(
            None,
            [BodyEdit(old_string="a", new_string="b"), {"old_string": "c", "new_string": "d", "replace_all": True}],
            "v~part",
            [("a", "b", False), ("c", "d", True)],
            True,
            id="edits_as_tuples_after_a_cut_read",
        ),
    ],
)
def test_body_change(body: str | None, edits: list[object] | None, version: str, expected_edits: list[object] | None, part: bool) -> None:
    change = as_sent(body_change, body=body, edits=edits, version=version)
    assert (change.edits, change.part) == (expected_edits, part)


# --- update: the fields ----------------------------------------------------------------


def _patch(**over: object) -> dict[str, object]:
    return {"title": None, "fields": None, "add": None, "remove": None, **over}


@pytest.mark.parametrize(
    ("over", "code", "details"),
    [
        pytest.param({"fields": {"parent": "project/8"}}, "server_owned_key", {"keys": ["parent"]}, id="parent_in_fields"),
        pytest.param(
            {"fields": {"created": "2001-01-01T00:00:00Z", "status": "x"}}, "server_owned_key", {"keys": ["created"]}, id="created"
        ),
        pytest.param({"fields": {"attachments": []}}, "server_owned_key", {"keys": ["attachments"]}, id="attachments_in_fields"),
        pytest.param({"add": {"id": ["x"]}}, "server_owned_key", {"keys": ["id"]}, id="server_owned_in_add"),
        pytest.param({"remove": {"type": ["x"]}}, "server_owned_key", {"keys": ["type"]}, id="server_owned_in_remove"),
        pytest.param({"add": {"status": ["open"]}}, "invalid_argument", {"argument": "add", "field": "status"}, id="add_on_a_plain_field"),
        pytest.param(
            {"remove": {"nope": ["x"]}}, "invalid_argument", {"argument": "remove", "field": "nope"}, id="remove_on_an_undeclared_field"
        ),
        pytest.param({"add": {"tags": "one"}}, "invalid_argument", {"argument": "add", "field": "tags"}, id="members_not_as_a_list"),
        pytest.param(
            {"add": {"relationship": {"trust": ["high"]}}},
            "invalid_argument",
            {"argument": "add", "field": "relationship.trust"},
            id="add_on_a_plain_field_inside_an_object",
        ),
        pytest.param({"title": "a\nb"}, "invalid_argument", {"argument": "title", "value": "a\nb"}, id="title_over_two_lines"),
    ],
)
def test_patch_args_refuses(over: dict[str, object], code: str, details: dict[str, object]) -> None:
    refusal = _refusal(patch_args, specs=_SPECS, **_patch(**over))
    assert refusal.code == code
    assert refusal.details == details


def test_patch_args() -> None:
    patch = as_sent(
        patch_args,
        specs=_SPECS,
        **_patch(
            title="Acme Ltd",
            fields={"status": None},
            add={"tags": ["a"], "relationship": {"influences": ["robin"]}},
            remove={"tags": ["b"]},
        ),
    )
    assert patch.fields == {"status": None, "title": "Acme Ltd"}
    assert patch.adding == {"tags": ["a"], "relationship": {"influences": ["robin"]}}
    assert patch.removing == {"tags": ["b"]}
