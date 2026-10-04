"""A `{n}` is a position among the files in the parent's folder, never an id (ADR 0036)."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import pytest

from a2kay.core.meta_schema import validate_type_definition
from a2kay.core.typed_errors import InvalidArgumentError
from a2kay.routers.entity import EntityRouter
from a2kay.routers.graph import GraphRouter
from a2kay.services.validation import ValidationService
from tests._helpers import run
from tests.conftest import build_vault

if TYPE_CHECKING:
    from pathlib import Path

    from tests.conftest import Vault


def _routers(tmp_path: Path) -> tuple[EntityRouter, GraphRouter, Vault]:
    v = build_vault(tmp_path)
    validation = ValidationService(schemas=v.ontology, ref_resolver=v.graph)
    entity = EntityRouter(vault_root=v.layout.vault_root, ontology=v.ontology, validation=validation, graph=v.graph, instance="kay-test")
    graph = GraphRouter(graph=v.graph, validation=validation, vault=v.layout.vault_root)
    run(entity.create(type_="project", id_="85", slug="acme", frontmatter={"title": "Acme"}))
    run(entity.create(type_="project", id_="90", slug="zephyr", frontmatter={"title": "Zephyr"}))
    return entity, graph, v


def _decide(entity: EntityRouter, parent: str, slug: str, args: dict[str, Any] | None = None) -> str:
    result = run(entity.create(type_="decision", slug=slug, parent=parent, frontmatter={"title": slug, "parent": parent}, args=args))
    return result.path


def test_numbering_restarts_in_each_project_while_ids_stay_vault_wide(tmp_path: Path) -> None:
    entity, _, _ = _routers(tmp_path)
    a = run(entity.create(type_="decision", slug="a", parent="85", frontmatter={"title": "a", "parent": "85"}))
    b = run(entity.create(type_="decision", slug="b", parent="85", frontmatter={"title": "b", "parent": "85"}))
    c = run(entity.create(type_="decision", slug="c", parent="90", frontmatter={"title": "c", "parent": "90"}))
    assert a.path == "Projects/085-acme/decisions/0001-a.md"
    assert b.path == "Projects/085-acme/decisions/0002-b.md"
    assert c.path == "Projects/090-zephyr/decisions/0001-c.md"
    assert len({a.uri, b.uri, c.uri}) == 3


def test_a_gap_is_not_refilled(tmp_path: Path) -> None:
    entity, _, _ = _routers(tmp_path)
    _decide(entity, "85", "a")
    second = run(entity.create(type_="decision", slug="b", parent="85", frontmatter={"title": "b", "parent": "85"}))
    _decide(entity, "85", "c")
    run(entity.delete(type_="decision", id_=second.uri.rsplit("/", 1)[-1]))
    assert _decide(entity, "85", "d") == "Projects/085-acme/decisions/0004-d.md"


def test_an_explicit_position_is_refused(tmp_path: Path) -> None:
    """A position is always minted by the file storage (entity-is-fields-and-meta D7)."""
    entity, _, _ = _routers(tmp_path)
    with pytest.raises(InvalidArgumentError, match="args_unexpected_keys"):
        _decide(entity, "85", "imported", args={"n": 7})


def test_a_move_takes_the_next_position_in_the_new_folder(tmp_path: Path) -> None:
    entity, _, _ = _routers(tmp_path)
    _decide(entity, "85", "first")
    moving = run(entity.create(type_="decision", slug="x", parent="85", frontmatter={"title": "x", "parent": "85"}))
    _decide(entity, "90", "y")
    decision_id = moving.uri.rsplit("/", 1)[-1]
    moved = run(entity.move(type_="decision", id_=decision_id, new_parent="90"))
    assert moved.new_path == "Projects/090-zephyr/decisions/0002-x.md"
    assert moved.uri == moving.uri


def test_a_position_without_a_parent_is_refused() -> None:
    reasons = validate_type_definition(
        {"name": "ledger", "file_pattern": "Ledger/{n:04}-{slug}.md", "when_to_use": "A row in a flat ledger."}
    )
    assert any("ordinal_without_parent" in r for r in reasons)


def test_two_files_sharing_a_position_are_reported_not_blocked(tmp_path: Path) -> None:
    entity, graph, v = _routers(tmp_path)
    _decide(entity, "85", "a")
    v.write("Projects/085-acme/decisions/0001-b.md", "---\ntype: decision\nid: 77\ntitle: b\n---\n")
    v.reindex()
    report = run(graph.validate_vault())
    clashes = [r for r in report.schema_findings if r.check == "duplicate_position"]
    assert len(clashes) == 1
    assert clashes[0].severity == "warn"
    assert "0001-a.md" in clashes[0].reason
    assert "0001-b.md" in clashes[0].reason
