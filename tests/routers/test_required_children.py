"""A required relation is a child the entity must contain (required-relations-are-children).

ADR 0027: `children:` is the kind's composition. A project's (test-only) timeline is a file in
the project's folder, so the check reads the index for that child, not a frontmatter key.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from a2kay.core.entity import Entity
from a2kay.routers.graph import GraphRouter
from a2kay.services.graph_indexer import index_vault
from a2kay.services.validation import ValidationService
from tests._helpers import run
from tests._vault import add_timeline_companion
from tests.conftest import build_vault

if TYPE_CHECKING:
    from pathlib import Path

_PROJECT = "---\ntype: project\ntitle: Acme Rollout\n---\nbody\n"
_TIMELINE = "---\ntype: timeline\n---\n# Timeline\n\n- 2026-09-30 — Kicked off.\n"


def _findings(tmp_path: Path, files: dict[str, str]) -> list[Any]:
    v = build_vault(tmp_path)
    add_timeline_companion(v.ontology)
    for rel, text in files.items():
        p = v.layout.vault_root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
    index_vault(v.layout.vault_root, v.ontology.schemas, v.graph)
    router = GraphRouter(graph=v.graph, validation=ValidationService(schemas=v.ontology, ref_resolver=v.graph), vault=v.layout.vault_root)
    return [f for f in run(router.validate_vault()).schema_findings if f.check == "required_relation"]


def test_a_project_with_its_timeline_passes(tmp_path: Path) -> None:
    assert _findings(tmp_path, {"Projects/007-acme/README.md": _PROJECT, "Projects/007-acme/timeline.md": _TIMELINE}) == []


def test_a_project_without_its_timeline_is_reported(tmp_path: Path) -> None:
    (finding,) = _findings(tmp_path, {"Projects/007-acme/README.md": _PROJECT})

    assert finding.type == "project"
    assert "project/7" in finding.reason
    assert "missing:timeline" in finding.reason
    assert finding.severity == "warn"


def test_a_write_does_not_check_children(tmp_path: Path) -> None:
    v = build_vault(tmp_path)
    add_timeline_companion(v.ontology)
    svc = ValidationService(schemas=v.ontology, ref_resolver=v.graph)

    result = svc.validate_entity(Entity(type="project", fields={"title": "Acme Rollout"}, body="body"))

    assert [f for f in (*result.warnings, *result.errors) if f.check == "required_relation"] == []
