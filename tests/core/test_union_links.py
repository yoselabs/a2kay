"""Union links — a link field may name several kinds: `link[company|person]` (strict-kind-fields)."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from a2kay.core.field_types import parse, type_token_error
from a2kay.core.schema import EntityType, FieldSpec
from a2kay.core.typed_errors import LinkTargetKindError
from a2kay.routers.entity import EntityRouter
from a2kay.services.graph_indexer import link_scopes
from a2kay.services.validation import ValidationService
from tests._helpers import run
from tests.conftest import build_vault

if TYPE_CHECKING:
    from pathlib import Path


def test_the_grammar_reads_a_union() -> None:
    assert parse("link[company|person]").link_target == "company|person"  # type: ignore[union-attr]
    assert parse("list[link[project|stage]]").is_list  # type: ignore[union-attr]
    assert FieldSpec(name="origin", type="link[company|person]").link_kinds == frozenset({"company", "person"})
    assert FieldSpec(name="about", type="list[link[any]]").link_kinds is None
    assert type_token_error("link[any|company]") is not None, "any already names every kind"
    assert type_token_error("link[company|]") is not None


def test_resolution_is_narrowed_to_the_named_kinds() -> None:
    project = EntityType(
        name="project", file_pattern="Projects/{slug}/README.md", fields=(FieldSpec(name="origin", type="link[company|person]"),)
    )

    assert link_scopes({"project": project})["project", "origin"] == frozenset({"company", "person"})


def test_a_union_link_accepts_each_named_kind_and_no_other(tmp_path: Path) -> None:
    v = build_vault(tmp_path, pack="kernel")
    project = v.ontology.get("project")
    v.ontology.upsert(project.model_copy(update={"fields": (*project.fields, FieldSpec(name="origin", type="link[note|person]"))}))
    validation = ValidationService(schemas=v.ontology, ref_resolver=v.graph)
    entity = EntityRouter(vault_root=v.layout.vault_root, ontology=v.ontology, validation=validation, graph=v.graph, instance="kay-test")
    run(entity.create(type_="note", slug="intro", frontmatter={"title": "Intro"}))
    run(entity.create(type_="person", slug="robin-vale", frontmatter={"title": "Robin Vale"}))
    run(entity.create(type_="project", slug="other", frontmatter={"title": "Other"}))

    run(entity.create(type_="project", slug="a", frontmatter={"title": "A", "origin": "[[note/intro]]"}))
    run(entity.create(type_="project", slug="b", frontmatter={"title": "B", "origin": "[[person/robin-vale]]"}))
    with pytest.raises(LinkTargetKindError, match="link_target"):
        run(entity.create(type_="project", slug="c", frontmatter={"title": "C", "origin": "[[project/other]]"}))
