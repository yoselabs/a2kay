"""A `{n}` is a position among the files in the parent's folder, never an id (ADR 0036)."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import pytest

from a2kay.core.meta_schema import validate_type_definition
from a2kay.core.typed_errors import ValidationFailedError
from a2kay.core.uri import parse_anchor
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
    run(entity.create(type_="project", id_="85", title="Acme"))
    run(entity.create(type_="project", id_="90", title="Zephyr"))
    return entity, graph, v


def _path(entity: EntityRouter, ref: str) -> str:
    """Where the store keeps ``ref`` — the operator's view; no verb result carries a path."""
    return entity._store.locate(parse_anchor(ref))


def _create(entity: EntityRouter, parent: str, title: str, fields: dict[str, Any] | None = None) -> str:
    return run(entity.create(type_="decision", parent=f"project/{parent}", title=title, fields=fields)).ref


def _decide(entity: EntityRouter, parent: str, title: str, fields: dict[str, Any] | None = None) -> str:
    return _path(entity, _create(entity, parent, title, fields))


def test_numbering_restarts_in_each_project_while_ids_stay_vault_wide(tmp_path: Path) -> None:
    entity, _, _ = _routers(tmp_path)
    a, b, c = _create(entity, "85", "a"), _create(entity, "85", "b"), _create(entity, "90", "c")
    assert _path(entity, a) == "Projects/085-acme/decisions/0001-a.md"
    assert _path(entity, b) == "Projects/085-acme/decisions/0002-b.md"
    assert _path(entity, c) == "Projects/090-zephyr/decisions/0001-c.md"
    assert len({a, b, c}) == 3


def test_a_gap_is_not_refilled(tmp_path: Path) -> None:
    entity, _, _ = _routers(tmp_path)
    _decide(entity, "85", "a")
    second = _create(entity, "85", "b")
    _decide(entity, "85", "c")
    run(entity.delete(ref=second))
    assert _decide(entity, "85", "d") == "Projects/085-acme/decisions/0004-d.md"


def test_an_explicit_position_is_refused(tmp_path: Path) -> None:
    """A position is always minted by the file storage (entity-is-fields-and-meta D7)."""
    entity, _, v = _routers(tmp_path)
    # No verb takes a pattern placeholder: an `n` is just a field the kind does not declare.
    with pytest.raises(ValidationFailedError, match="undeclared_field"):
        _decide(entity, "85", "imported", fields={"n": 7})
    assert not (v.layout.vault_root / "Projects/085-acme/decisions").exists()


def test_a_move_takes_the_next_position_in_the_new_folder(tmp_path: Path) -> None:
    entity, _, _ = _routers(tmp_path)
    _decide(entity, "85", "first")
    moving = _create(entity, "85", "x")
    _decide(entity, "90", "y")
    version = run(entity.read(ref=moving)).meta.version
    moved = run(entity.update(ref=moving, version=version, parent="project/90"))
    assert _path(entity, moving) == "Projects/090-zephyr/decisions/0002-x.md"
    assert moved.ref == moving


def test_a_position_without_a_parent_is_refused() -> None:
    reasons = validate_type_definition(
        {"name": "ledger", "file_pattern": "Ledger/{n:04}-{slug}.md", "shape": "leaf", "when_to_use": "A row in a flat ledger."}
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
