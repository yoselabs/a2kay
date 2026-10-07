"""A child is stored one way: as a file in its parent's folder (one-way-to-store-children).

A project's timeline is `Projects/<n>-<slug>/timeline.md`. A `timeline:` frontmatter key would be
a second spelling of the same child, so it is refused on write, reported by the doctor, and never
read as the relation. (The `timeline` child is test-only: `add_timeline_companion`.)
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from a2kay.core.entity import Entity
from a2kay.core.schema import EntityType, FieldSpec
from a2kay.core.typed_errors import ValidationFailedError
from a2kay.routers.graph import GraphRouter
from a2kay.services.graph_indexer import index_vault
from a2kay.services.validation import ValidationService
from tests._helpers import run
from tests._vault import add_timeline_companion
from tests.conftest import build_vault

if TYPE_CHECKING:
    from pathlib import Path

_TIMELINE = "---\ntype: timeline\n---\n# Timeline\n\n- 2026-09-30 — Kicked off.\n"


def test_a_timeline_written_as_a_field_is_refused(tmp_path: Path) -> None:
    v = build_vault(tmp_path)
    add_timeline_companion(v.ontology)
    from a2kay.routers.entity import EntityRouter  # noqa: PLC0415

    validation = ValidationService(schemas=v.ontology, ref_resolver=v.graph)
    entity = EntityRouter(vault_root=v.layout.vault_root, ontology=v.ontology, validation=validation, graph=v.graph, instance="kay-test")

    with pytest.raises(ValidationFailedError, match="relation_as_field"):
        run(entity.create(type_="project", title="Acme Rollout", fields={"timeline": "[[timeline/x]]"}))


def test_the_doctor_reports_one_on_disk_and_the_index_ignores_it(tmp_path: Path) -> None:
    v = build_vault(tmp_path)
    add_timeline_companion(v.ontology)
    root = v.layout.vault_root
    (root / "Projects/007-acme").mkdir(parents=True)
    readme = "---\ntype: project\ntitle: Acme\ntimeline: '[[Acme timeline]]'\n---\nbody\n"
    (root / "Projects/007-acme/README.md").write_text(readme, encoding="utf-8")
    (root / "Projects/007-acme/timeline.md").write_text(_TIMELINE, encoding="utf-8")
    index_vault(root, v.ontology.schemas, v.graph)
    router = GraphRouter(graph=v.graph, validation=ValidationService(schemas=v.ontology, ref_resolver=v.graph), vault=root)

    (finding,) = [f for f in run(router.doctor()).schema_findings if f.check == "relation_as_field"]

    assert "project/7" in finding.reason
    assert "timeline" in finding.reason
    assert finding.severity == "block"
    assert [e for e in v.graph.outgoing("kay://entity/project/7") if e.edge_type == "timeline"] == []


def _schemas() -> dict[str, EntityType]:
    company = EntityType(name="company", file_pattern="Companies/{slug}.md", shape="leaf", fields=(FieldSpec(name="title", type="string"),))
    person = EntityType(
        name="person",
        file_pattern="People/{slug}.md",
        shape="leaf",
        fields=(FieldSpec(name="title", type="string"), FieldSpec(name="employer", type="link[company]", required=True)),
    )
    return {"company": company, "person": person}


def test_a_required_link_is_a_field() -> None:
    svc = ValidationService(schemas=_schemas())

    missing = svc.validate_entity(Entity(type="person", fields={"title": "Robin Vale"}))
    present = svc.validate_entity(Entity(type="person", fields={"title": "Robin Vale", "employer": "[[company/acme]]"}))

    assert [f.check for f in missing.errors] == ["required_field"]
    assert [f for f in (*present.warnings, *present.errors) if f.check in {"required_field", "relation_as_field"}] == []
