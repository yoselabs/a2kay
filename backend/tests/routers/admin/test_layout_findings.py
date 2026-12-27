"""The validator lints the file layout ADR 0036 fixes (layout-is-linted).

Two findings make a layout migration "validate, fix every finding, validate again":

* ``id_written_twice`` — a frontmatter ``id`` beside a name that already carries one;
* ``unplaced_file`` — a file declaring a kind whose name fits none of that kind's
  patterns, which is otherwise silently not an entity.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from a2kay.routers.graph import GraphRouter
from a2kay.services.graph.indexer import index_vault
from a2kay.services.validation import DEFAULT_SEVERITY, ValidationService
from tests._helpers import run
from tests.conftest import build_vault

if TYPE_CHECKING:
    from pathlib import Path

    from a2kay.wire.models import SchemaFindingRow
    from tests.conftest import Vault


def _vault(tmp_path: Path, files: dict[str, str]) -> tuple[Vault, GraphRouter]:
    v = build_vault(tmp_path)
    for rel, text in files.items():
        p = v.layout.vault_root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
    index_vault(v.layout.vault_root, v.ontology.schemas, v.graph)
    validation = ValidationService(schemas=v.ontology, ref_resolver=v.graph)
    return v, GraphRouter(graph=v.graph, validation=validation, vault=v.layout.vault_root)


def _findings(router: GraphRouter, check: str) -> list[SchemaFindingRow]:
    return [f for f in run(router.validate_vault()).schema_findings if f.check == check]


# --- id_written_twice ----------------------------------------------------------


def test_a_matching_copy_of_the_id_is_reported(tmp_path: Path) -> None:
    _, router = _vault(tmp_path, {"Projects/085-x/README.md": "---\ntype: project\nid: 85\ntitle: X\n---\n"})

    (finding,) = _findings(router, "id_written_twice")

    assert "project/85" in finding.reason
    assert "disagree" not in finding.reason
    assert finding.severity == "warn"


def test_a_disagreeing_copy_says_so(tmp_path: Path) -> None:
    v, router = _vault(tmp_path, {"Projects/052-x/README.md": "---\ntype: project\nid: '42'\ntitle: X\n---\n"})

    (finding,) = _findings(router, "id_written_twice")

    assert "42" in finding.reason
    assert "052" in finding.reason
    assert "disagree" in finding.reason
    assert v.graph.get_node("kay://entity/project/52") is not None


def test_an_id_written_only_in_frontmatter_is_not_reported(tmp_path: Path) -> None:
    _, router = _vault(
        tmp_path,
        {
            "Projects/136-a2kay/README.md": "---\ntype: project\ntitle: a2kay\n---\n",
            "Projects/136-a2kay/docs/go.md": "---\ntype: doc\nid: go\ntitle: Go\n---\n",
        },
    )

    assert _findings(router, "id_written_twice") == []


# --- unplaced_file -------------------------------------------------------------


def test_an_unpadded_folder_is_reported(tmp_path: Path) -> None:
    v, router = _vault(tmp_path, {"Orgs/94-vestaboard/README.md": "---\ntype: org\ntitle: Vestaboard\n---\n"})

    (finding,) = _findings(router, "unplaced_file")

    assert "Orgs/94-vestaboard/README.md" in finding.reason
    assert finding.type == "org"
    assert v.ontology.schemas["org"].file_pattern in finding.reason
    assert finding.severity == "warn"


def test_a_letter_suffixed_id_is_reported(tmp_path: Path) -> None:
    _, router = _vault(tmp_path, {"Projects/146c-Pied Piper Hotels/README.md": "---\ntype: project\ntitle: Pied Piper Hotels\n---\n"})

    assert [f.type for f in _findings(router, "unplaced_file")] == ["project"]


def test_a_note_without_a_kind_or_a_placed_entity_is_not_reported(tmp_path: Path) -> None:
    _, router = _vault(
        tmp_path,
        {
            "backlog.md": "# Backlog\n",
            "ideas.md": "---\ntype: not-a-kind\n---\n",
            "Orgs/094-vestaboard/README.md": "---\ntype: org\ntitle: Vestaboard\n---\n",
        },
    )

    assert _findings(router, "unplaced_file") == []


def test_both_default_to_warn() -> None:
    assert DEFAULT_SEVERITY["id_written_twice"] == DEFAULT_SEVERITY["unplaced_file"] == "warn"
