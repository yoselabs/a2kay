"""Fields kay-vault's data needed and the ontology could not say (vault-kind-fields)."""

from __future__ import annotations

from typing import TYPE_CHECKING

from a2kay.core.uri import inline_uri
from tests._helpers import run
from tests._vault import init_and_build

if TYPE_CHECKING:
    from pathlib import Path

    from a2kay.app import Components


def _k(tmp_path: Path) -> Components:
    c = init_and_build("t", vault_root=tmp_path / "vault", config_root=tmp_path / "cfg", pack="k")
    for slug, title in (("Acme Consulting", "Acme Consulting"), ("Stark Assurance", "Stark Assurance")):
        run(c.entity_router.create(type_="company", slug=slug, frontmatter={"title": title}))
    return c


def _targets(c: Components, uri: str, edge_type: str) -> list[str | None]:
    return [e.target_uri for e in c.graph.outgoing(uri) if e.edge_type == edge_type]


def test_a_presale_brought_by_a_company_for_a_client(tmp_path: Path) -> None:
    c = _k(tmp_path)

    created = run(
        c.entity_router.create(
            type_="project",
            slug="Stark Assurance-see",
            frontmatter={"title": "Wonka Retail", "origin": "[[company/1|Acme Consulting]]", "client": "[[company/2|Stark Assurance]]"},
        )
    )

    assert _targets(c, created.uri, "origin") == ["kay://entity/company/1"]
    assert _targets(c, created.uri, "client") == ["kay://entity/company/2"]


def test_research_used_in_a_project_is_a_backlink_on_the_research(tmp_path: Path) -> None:
    c = _k(tmp_path)
    research = run(c.entity_router.create(type_="research", slug="harnesses", frontmatter={"title": "Agent harnesses"}))
    research_id = research.uri.rsplit("/", 1)[-1]

    project = run(
        c.entity_router.create(
            type_="project",
            slug="kay",
            frontmatter={"title": "Kay", "research": [f"[[research/{research_id}|Agent harnesses]]"]},
        )
    )

    assert project.uri in {e.source_uri for e in c.graph.backlinks(research.uri)}


def test_employment_keeps_its_history(tmp_path: Path) -> None:
    c = _k(tmp_path)
    employment = [
        {"company": "[[company/2|Stark Assurance]]", "role": "Analyst", "until": "2025-11"},
        {"company": "[[company/1|Acme Consulting]]", "role": "Solution Architect", "since": "2025-12"},
    ]

    person = run(c.entity_router.create(type_="person", slug="robin-vale", frontmatter={"title": "Robin Vale", "employment": employment}))

    items = [inline_uri("employment", person.uri, e["company"]) for e in employment]
    assert [_targets(c, uri, "company") for uri in items] == [["kay://entity/company/2"], ["kay://entity/company/1"]]
    stored = run(c.entity_router.read(type_="person", id_=person.uri.rsplit("/", 1)[-1])).frontmatter["employment"]
    assert [e.get("until") for e in stored] == ["2025-11", None], "the item without until is the current one"


def test_an_inline_statement_is_indexed_as_a_node_of_its_owner(tmp_path: Path) -> None:
    """Uses the test-only `note` kind: no shipped kind carries `statements` since ontology-v2."""
    c = _k(tmp_path)

    note = run(
        c.entity_router.create(
            type_="note", slug="duckdb", frontmatter={"title": "Pick DuckDB", "statements": [{"content": "DuckDB holds the graph"}]}
        )
    )

    node = c.graph.get_node(inline_uri("statement", note.uri, "DuckDB holds the graph"))
    assert node is not None
    assert node.derived_from == note.uri
