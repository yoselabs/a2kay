"""Identity is padding-insensitive on the WRITE path too (ADR 0032).

ADR 0032: "Numeric ids are padding-insensitive **everywhere**: node identity,
``[[kind/id]]`` / bare ``[[id]]`` resolution, and the mismatch check." The indexer
honoured that (the file storage's ``identify`` canonicalizes); the entity router did not
(``_entity_helpers._uri`` built the URI from the raw value), so a padded id produced
a ``CreateResult.uri`` naming a node the graph does not contain, and the graph half
of ``create``'s id-collision guard could never fire.

``decision`` is ``{parent_path}/decisions/{n:04}-{slug}.md`` — a shipped padded type,
and the same shape as this repo's own ``adr``.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from a2kay.core.typed_errors import ValidationError
from a2kay.routers.entity import EntityRouter
from a2kay.services.validation import ValidationService
from tests._helpers import run
from tests.conftest import build_vault

if TYPE_CHECKING:
    from pathlib import Path

    from a2kay.services.graph_store import GraphStore


def _setup(tmp_path: Path) -> tuple[EntityRouter, GraphStore]:
    v = build_vault(tmp_path)
    layout, ontology, graph = v.layout, v.ontology, v.graph
    validation = ValidationService(schemas=ontology.schemas, ref_resolver=graph)
    entity = EntityRouter(vault_root=layout.vault_root, ontology=ontology, validation=validation, graph=graph, instance="kay-test")
    run(entity.create(type_="project", id_="136", slug="a2kay", frontmatter={"title": "a2kay"}))
    return entity, graph


def test_create_with_a_padded_id_returns_a_uri_the_graph_contains(tmp_path: Path) -> None:
    entity, graph = _setup(tmp_path)
    out = run(entity.create(type_="decision", id_="0001", slug="one", parent="136", frontmatter={"title": "One"}))
    assert graph.get_node(out.uri) is not None, f"{out.uri} names no node"


def test_minted_id_returns_a_uri_the_graph_contains(tmp_path: Path) -> None:
    entity, graph = _setup(tmp_path)
    out = run(entity.create(type_="decision", slug="minted", parent="136", frontmatter={"title": "Minted"}))
    assert graph.get_node(out.uri) is not None, f"{out.uri} names no node"


def test_read_accepts_the_padded_spelling(tmp_path: Path) -> None:
    entity, _graph = _setup(tmp_path)
    run(entity.create(type_="decision", id_="0007", slug="seven", parent="136", frontmatter={"title": "Seven"}))
    assert run(entity.read(type_="decision", id_="0007")).uri == run(entity.read(type_="decision", id_="7")).uri


def test_collision_guard_sees_the_graph_for_a_padded_type(tmp_path: Path) -> None:
    """A second create with the same id but a different slug lands on a different
    PATH, so only the graph half of the guard can refuse it."""
    entity, _graph = _setup(tmp_path)
    run(entity.create(type_="decision", id_="0001", slug="one", parent="136", frontmatter={"title": "One"}))
    with pytest.raises(ValidationError) as exc:
        run(entity.create(type_="decision", id_="0001", slug="different-slug", parent="136", frontmatter={"title": "Dup"}))
    assert exc.value.details["reason"] == "id_exists"
