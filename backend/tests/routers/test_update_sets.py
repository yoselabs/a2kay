"""A set changes by add and remove, never by resending it (fields-sets).

`fields={"evidence": [x]}` used to replace the list: an agent adding one link deleted the
others. A set field now takes `add` and `remove`, member by member, and `fields` on it is
refused. Inline items are a set keyed by `id`, else their key.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from a2kay.core.typed_errors import InvalidArgumentError
from tests._helpers import as_map, as_sent, as_str, latest, maps, run
from tests.conftest import build_vault

if TYPE_CHECKING:
    from pathlib import Path

    from a2kay.routers.entity import EntityRouter


_ACME = "Robin works at Acme"
_THREE = [{"content": _ACME}, {"content": "Robin lives in Lisbon"}, {"content": "Robin speaks Portuguese", "citations": ["wiki"]}]


def _entity(tmp_path: Path) -> EntityRouter:
    entity = build_vault(tmp_path).entity_router()
    run(entity.create(type_="note", title="Acme", fields={"statements": _THREE}))
    return entity


def _statements(entity: EntityRouter) -> list[dict[str, object]]:
    return [dict(s) for s in maps(run(entity.read(ref="note/acme")).fields["statements"])]


def _assessments(tmp_path: Path) -> tuple[EntityRouter, str]:
    """Three assessments, the third depending on the first two."""
    entity = build_vault(tmp_path).entity_router()
    one = run(entity.create(type_="assessment", fields={"source_lost": "fixture"}, title="Small teams ship faster", body="Notes.\n")).ref
    two = run(entity.create(type_="assessment", fields={"source_lost": "fixture"}, title="Agents need lint", body="Notes.\n")).ref
    run(entity.create(type_="assessment", fields={"source_lost": "fixture"}, title="Harnesses matter", body="Notes.\n"))
    made = run(
        entity.create(
            type_="assessment",
            title="Lint makes small teams faster",
            fields={"source_lost": "fixture", "depends_on": [one, two]},
            body="Notes.\n",
        )
    )
    return entity, made.ref


def _refs(entity: EntityRouter, ref: str, field: str) -> list[str]:
    return [as_str(link["ref"]) for link in maps(run(entity.read(ref=ref)).fields.get(field, []))]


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
def test_one_statement_changes_its_siblings_stay(tmp_path: Path, added: dict[str, object], expected: list[dict[str, object]]) -> None:
    entity = _entity(tmp_path)

    run(entity.update(ref="note/acme", version=latest(entity, "note/acme"), add={"statements": [added]}))

    assert _statements(entity) == expected


def test_an_item_is_removed_by_key(tmp_path: Path) -> None:
    entity = _entity(tmp_path)

    out = run(entity.update(ref="note/acme", version=latest(entity, "note/acme"), remove={"statements": [{"content": _ACME}]}))

    assert _statements(entity) == _THREE[1:]
    assert out.members == {"statements": ["Robin lives in Lisbon", "Robin speaks Portuguese"]}


def test_adding_one_link_keeps_the_others(tmp_path: Path) -> None:
    entity, ref = _assessments(tmp_path)

    out = run(entity.update(ref=ref, version=latest(entity, ref), add={"depends_on": ["assessment/3"]}))

    assert _refs(entity, ref, "depends_on") == ["assessment/1", "assessment/2", "assessment/3"]
    assert out.changed
    assert out.members == {"depends_on": ["assessment/1", "assessment/2", "assessment/3"]}


def test_adding_a_link_already_there_changes_nothing(tmp_path: Path) -> None:
    entity, ref = _assessments(tmp_path)

    out = run(entity.update(ref=ref, version=latest(entity, ref), add={"depends_on": ["[[assessment/1]]"]}))

    assert not out.changed
    assert _refs(entity, ref, "depends_on") == ["assessment/1", "assessment/2"]


@pytest.mark.parametrize(
    ("change", "expected"),
    [
        pytest.param({"remove": {"depends_on": ["[[assessment/2]]"]}}, ["assessment/1"], id="removing_one_link_keeps_the_others"),
        pytest.param(
            {"remove": {"depends_on": ["assessment/1", "assessment/2"]}, "add": {"depends_on": ["assessment/3"]}},
            ["assessment/3"],
            id="remove_then_add_replaces_a_set_in_one_write",
        ),
    ],
)
def test_removing_one_link_keeps_the_others(tmp_path: Path, change: dict[str, object], expected: list[str]) -> None:
    entity, ref = _assessments(tmp_path)

    run(as_sent(entity.update, ref=ref, version=latest(entity, ref), **change))

    assert _refs(entity, ref, "depends_on") == expected


def test_a_remove_that_matches_nothing_is_no_change(tmp_path: Path) -> None:
    entity, ref = _assessments(tmp_path)

    out = run(entity.update(ref=ref, version=latest(entity, ref), remove={"depends_on": ["assessment/3"]}))

    assert not out.changed


@pytest.mark.parametrize(
    "change",
    [
        pytest.param({"remove": {"depends_on": ["assessment/1", "assessment/2"]}}, id="removing_the_last_member"),
        pytest.param({"fields": {"depends_on": None}}, id="a_null_in_fields"),
    ],
)
def test_removing_the_last_member_removes_the_field(tmp_path: Path, change: dict[str, object]) -> None:
    entity, ref = _assessments(tmp_path)

    run(as_sent(entity.update, ref=ref, version=latest(entity, ref), **change))

    assert "depends_on" not in run(entity.read(ref=ref)).fields


def test_a_set_inside_an_object_changes_by_add(tmp_path: Path) -> None:
    entity = build_vault(tmp_path).entity_router()
    robin = run(entity.create(type_="person", title="Robin Vale")).ref
    sam = run(entity.create(type_="person", title="Sam Okoro")).ref
    relationship = {"trust": "high", "influences": [robin]}
    ref = run(entity.create(type_="person", title="Ana Lima", fields={"relationship": relationship})).ref

    out = run(entity.update(ref=ref, version=latest(entity, ref), add={"relationship": {"influences": [sam]}}))

    relationship = as_map(run(entity.read(ref=ref)).fields["relationship"])
    assert [link["ref"] for link in maps(relationship["influences"])] == [robin, sam]
    assert relationship["trust"] == "high"
    assert out.members == {"relationship.influences": [robin, sam]}


def test_a_declared_object_merges_by_key(tmp_path: Path) -> None:
    entity = build_vault(tmp_path).entity_router()
    ref = run(entity.create(type_="person", title="Ana Lima", fields={"relationship": {"status": "active", "trust": "high"}})).ref

    run(entity.update(ref=ref, version=latest(entity, ref), fields={"relationship": {"trust": None, "status": "paused"}}))

    assert run(entity.read(ref=ref)).fields["relationship"] == {"status": "paused"}


def test_an_update_without_a_version_is_refused(tmp_path: Path) -> None:
    entity = _entity(tmp_path)

    with pytest.raises(InvalidArgumentError, match="version is required"):
        run(entity.update(ref="note/acme", title="Acme Ltd"))
