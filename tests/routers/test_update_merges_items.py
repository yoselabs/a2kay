"""An update merges inline items by key and carries the version it read (update-merges-items).

Changing one statement used to mean sending the whole `statements:` list back, and an
agent rewriting the list could drop its siblings. A stale write went through whenever
the agent forgot the optional precondition.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import pytest

from a2kay.core.item_merge import merge_items
from a2kay.core.typed_errors import VersionConflictError
from a2kay.routers.entity import EntityRouter
from a2kay.services.validation import ValidationService
from tests._helpers import run
from tests.conftest import build_vault

if TYPE_CHECKING:
    from pathlib import Path

_ACME = "Robin works at Acme"
_THREE = [{"content": _ACME}, {"content": "Robin lives in Lisbon"}, {"content": "Robin speaks Portuguese", "confidence": "high"}]


def _entity(tmp_path: Path) -> EntityRouter:
    v = build_vault(tmp_path)
    validation = ValidationService(schemas=v.ontology, ref_resolver=v.graph)
    entity = EntityRouter(vault_root=v.layout.vault_root, ontology=v.ontology, validation=validation, graph=v.graph, instance="kay-test")
    run(entity.create(type_="company", id_="1", slug="acme", frontmatter={"title": "Acme", "statements": _THREE}))
    return entity


def _statements(entity: EntityRouter) -> list[dict[str, Any]]:
    return [dict(s) for s in run(entity.read(type_="company", id_="1")).frontmatter["statements"]]


def _version(entity: EntityRouter) -> str:
    return run(entity.read(type_="company", id_="1")).version


def test_one_statement_changes_its_siblings_stay(tmp_path: Path) -> None:
    entity = _entity(tmp_path)

    run(
        entity.update(
            type_="company", id_="1", version=_version(entity), frontmatter={"statements": [{"content": _ACME, "confidence": "low"}]}
        )
    )

    assert _statements(entity) == [{"content": _ACME, "confidence": "low"}, *_THREE[1:]]


def test_an_unmatched_item_is_appended(tmp_path: Path) -> None:
    entity = _entity(tmp_path)

    run(entity.update(type_="company", id_="1", version=_version(entity), frontmatter={"statements": [{"content": "Robin plays chess"}]}))

    assert _statements(entity) == [*_THREE, {"content": "Robin plays chess"}]


def test_an_item_is_removed_by_key(tmp_path: Path) -> None:
    entity = _entity(tmp_path)

    run(
        entity.update(type_="company", id_="1", version=_version(entity), frontmatter={"statements": [{"content": _ACME, "$delete": True}]})
    )

    assert _statements(entity) == _THREE[1:]


def test_merge_keeps_unsent_fields_and_ignores_a_delete_that_matches_nothing() -> None:
    stored = [{"id": "a", "content": "x", "confidence": "high"}, {"content": "y"}]
    sent = [{"id": "a", "content": "x2"}, {"content": "gone", "$delete": True}]

    assert merge_items(stored, sent, key="content") == [{"id": "a", "content": "x2", "confidence": "high"}, {"content": "y"}]


def test_a_stale_update_is_refused_with_the_current_entity(tmp_path: Path) -> None:
    entity = _entity(tmp_path)
    stale = _version(entity)
    run(entity.update(type_="company", id_="1", version=stale, frontmatter={"website": "acme.example"}))
    fresh = _version(entity)

    with pytest.raises(VersionConflictError) as exc:
        run(entity.update(type_="company", id_="1", version=stale, frontmatter={"country": "PT"}))

    current = exc.value.details["current"]
    assert current["version"] == fresh
    assert current["frontmatter"]["website"] == "acme.example"
    assert "country" not in run(entity.read(type_="company", id_="1")).frontmatter
    assert not list(tmp_path.rglob("*.conflict.*"))


def test_force_skips_the_comparison(tmp_path: Path) -> None:
    entity = _entity(tmp_path)
    stale = _version(entity)
    run(entity.update(type_="company", id_="1", version=stale, frontmatter={"website": "acme.example"}))

    run(entity.update(type_="company", id_="1", version=stale, force=True, frontmatter={"country": "PT"}))

    assert run(entity.read(type_="company", id_="1")).frontmatter["country"] == "PT"


def test_an_update_without_a_version_is_refused(tmp_path: Path) -> None:
    entity = _entity(tmp_path)

    with pytest.raises(TypeError, match="version"):
        run(entity.update(type_="company", id_="1", frontmatter={"country": "PT"}))  # type: ignore[call-arg]
