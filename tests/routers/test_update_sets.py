"""A set changes by add and remove, never by resending it (fields-sets).

`fields={"evidence": [x]}` used to replace the list: an agent adding one link deleted the
others. A set field now takes `add` and `remove`, member by member, and `fields` on it is
refused. Inline items are a set keyed by `id`, else their key.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import pytest

from a2kay.core.typed_errors import InvalidArgumentError
from a2kay.routers.entity import EntityRouter
from a2kay.services.validation import ValidationService
from tests._helpers import run
from tests.conftest import build_vault

if TYPE_CHECKING:
    from pathlib import Path

_ACME = "Robin works at Acme"
_THREE = [{"content": _ACME}, {"content": "Robin lives in Lisbon"}, {"content": "Robin speaks Portuguese", "citations": ["wiki"]}]


def _router(tmp_path: Path) -> EntityRouter:
    v = build_vault(tmp_path)
    validation = ValidationService(schemas=v.ontology, ref_resolver=v.graph)
    return EntityRouter(vault_root=v.layout.vault_root, ontology=v.ontology, validation=validation, graph=v.graph, instance="kay-test")


def _entity(tmp_path: Path) -> EntityRouter:
    entity = _router(tmp_path)
    run(entity.create(type_="note", title="Acme", fields={"statements": _THREE}))
    return entity


def _statements(entity: EntityRouter) -> list[dict[str, Any]]:
    return [dict(s) for s in run(entity.read(ref="note/acme")).fields["statements"]]


def _version(entity: EntityRouter, ref: str = "note/acme") -> str:
    return run(entity.read(ref=ref)).meta.version


def _claims(tmp_path: Path) -> tuple[EntityRouter, str]:
    """Three claims, the third depending on the first two."""
    entity = _router(tmp_path)
    one = run(entity.create(type_="claim", title="Small teams ship faster")).ref
    two = run(entity.create(type_="claim", title="Agents need lint")).ref
    run(entity.create(type_="claim", title="Harnesses matter"))
    made = run(entity.create(type_="claim", title="Lint makes small teams faster", fields={"depends_on": [one, two]}))
    return entity, made.ref


def _refs(entity: EntityRouter, ref: str, field: str) -> list[str]:
    return [link["ref"] for link in run(entity.read(ref=ref)).fields.get(field, [])]


@pytest.mark.parametrize(
    ("added", "expected"),
    [
        pytest.param(
            {"content": _ACME, "citations": ["crm"]},
            [{"content": _ACME, "citations": ["crm"]}, *_THREE[1:]],
            id="one_statement_changes_its_siblings_stay",
        ),
        pytest.param({"content": "Robin plays chess"}, [*_THREE, {"content": "Robin plays chess"}], id="an_unmatched_item_is_appended"),
    ],
)
def test_one_statement_changes_its_siblings_stay(tmp_path: Path, added: dict[str, Any], expected: list[dict[str, Any]]) -> None:
    entity = _entity(tmp_path)

    run(entity.update(ref="note/acme", version=_version(entity), add={"statements": [added]}))

    assert _statements(entity) == expected


def test_an_item_is_removed_by_key(tmp_path: Path) -> None:
    entity = _entity(tmp_path)

    out = run(entity.update(ref="note/acme", version=_version(entity), remove={"statements": [{"content": _ACME}]}))

    assert _statements(entity) == _THREE[1:]
    assert out.members == {"statements": ["Robin lives in Lisbon", "Robin speaks Portuguese"]}


def test_adding_one_link_keeps_the_others(tmp_path: Path) -> None:
    entity, ref = _claims(tmp_path)

    out = run(entity.update(ref=ref, version=_version(entity, ref), add={"depends_on": ["claim/3"]}))

    assert _refs(entity, ref, "depends_on") == ["claim/1", "claim/2", "claim/3"]
    assert out.changed
    assert out.members == {"depends_on": ["claim/1", "claim/2", "claim/3"]}


def test_adding_a_link_already_there_changes_nothing(tmp_path: Path) -> None:
    entity, ref = _claims(tmp_path)

    out = run(entity.update(ref=ref, version=_version(entity, ref), add={"depends_on": ["[[claim/1]]"]}))

    assert not out.changed
    assert _refs(entity, ref, "depends_on") == ["claim/1", "claim/2"]


@pytest.mark.parametrize(
    ("change", "expected"),
    [
        pytest.param({"remove": {"depends_on": ["[[claim/2]]"]}}, ["claim/1"], id="removing_one_link_keeps_the_others"),
        pytest.param(
            {"remove": {"depends_on": ["claim/1", "claim/2"]}, "add": {"depends_on": ["claim/3"]}},
            ["claim/3"],
            id="remove_then_add_replaces_a_set_in_one_write",
        ),
    ],
)
def test_removing_one_link_keeps_the_others(tmp_path: Path, change: dict[str, Any], expected: list[str]) -> None:
    entity, ref = _claims(tmp_path)

    run(entity.update(ref=ref, version=_version(entity, ref), **change))

    assert _refs(entity, ref, "depends_on") == expected


def test_a_remove_that_matches_nothing_is_no_change(tmp_path: Path) -> None:
    entity, ref = _claims(tmp_path)

    out = run(entity.update(ref=ref, version=_version(entity, ref), remove={"depends_on": ["claim/3"]}))

    assert not out.changed


@pytest.mark.parametrize(
    "change",
    [
        pytest.param({"remove": {"depends_on": ["claim/1", "claim/2"]}}, id="removing_the_last_member"),
        pytest.param({"fields": {"depends_on": None}}, id="a_null_in_fields"),
    ],
)
def test_removing_the_last_member_removes_the_field(tmp_path: Path, change: dict[str, Any]) -> None:
    entity, ref = _claims(tmp_path)

    run(entity.update(ref=ref, version=_version(entity, ref), **change))

    assert "depends_on" not in run(entity.read(ref=ref)).fields


def test_a_set_sent_in_fields_is_refused(tmp_path: Path) -> None:
    entity, ref = _claims(tmp_path)
    before = _version(entity, ref)

    with pytest.raises(InvalidArgumentError) as err:
        run(entity.update(ref=ref, version=before, fields={"depends_on": ["claim/3"]}))

    assert err.value.details["argument"] == "fields"
    assert err.value.details["field"] == "depends_on"
    assert "add" in (err.value.hint or "") and "remove" in (err.value.hint or "")
    assert _version(entity, ref) == before


@pytest.mark.parametrize(
    ("argument", "field", "members"),
    [
        pytest.param("add", "status", ["open"], id="add_on_a_field_that_is_not_a_set"),
        pytest.param("remove", "nope", ["x"], id="an_undeclared_field"),
    ],
)
def test_a_set_verb_on_a_field_that_is_not_a_set_is_refused(tmp_path: Path, argument: str, field: str, members: list[str]) -> None:
    entity, ref = _claims(tmp_path)

    with pytest.raises(InvalidArgumentError) as err:
        change: dict[str, Any] = {argument: {field: members}}
        run(entity.update(ref=ref, version=_version(entity, ref), **change))

    assert err.value.details == {"argument": argument, "field": field}


def test_a_set_inside_an_object_changes_by_add(tmp_path: Path) -> None:
    entity = _router(tmp_path)
    robin = run(entity.create(type_="person", title="Robin Vale")).ref
    sam = run(entity.create(type_="person", title="Sam Okoro")).ref
    relationship = {"trust": "high", "influences": [robin]}
    ref = run(entity.create(type_="person", title="Ana Lima", fields={"relationship": relationship})).ref

    out = run(entity.update(ref=ref, version=_version(entity, ref), add={"relationship": {"influences": [sam]}}))

    relationship = run(entity.read(ref=ref)).fields["relationship"]
    assert [link["ref"] for link in relationship["influences"]] == [robin, sam]
    assert relationship["trust"] == "high"
    assert out.members == {"relationship.influences": [robin, sam]}


def test_a_set_inside_an_object_sent_in_fields_is_refused(tmp_path: Path) -> None:
    entity = _router(tmp_path)
    ref = run(entity.create(type_="person", title="Ana Lima", fields={"relationship": {"trust": "high"}})).ref

    with pytest.raises(InvalidArgumentError) as err:
        run(entity.update(ref=ref, version=_version(entity, ref), fields={"relationship": {"influences": ["x"]}}))

    assert err.value.details["field"] == "relationship.influences"


def test_a_declared_object_merges_by_key(tmp_path: Path) -> None:
    entity = _router(tmp_path)
    ref = run(entity.create(type_="person", title="Ana Lima", fields={"relationship": {"status": "active", "trust": "high"}})).ref

    run(entity.update(ref=ref, version=_version(entity, ref), fields={"relationship": {"trust": None, "status": "paused"}}))

    assert run(entity.read(ref=ref)).fields["relationship"] == {"status": "paused"}


def test_an_update_without_a_version_is_refused(tmp_path: Path) -> None:
    entity = _entity(tmp_path)

    with pytest.raises(TypeError, match="version"):
        run(entity.update(ref="note/acme", title="Acme Ltd"))  # type: ignore[call-arg]
