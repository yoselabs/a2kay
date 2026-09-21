"""`entity.list` and `graph.query` must answer the same question (a2kay-641.3).

`graph.query` is a strict superset of `entity.list` — it takes `type` plus `parent`,
`backlinks_of`, `outgoing_of`, `where` and `transitive`, where the list verb takes only
`type`/`limit`/`cursor` — and both return `Page[EntitySummary]` whose every field is a
`node` column. The list verb is kept only because deleting it is blocked one level away:
`ctx.list()` is in the job rehydration map and the `graph_*` verbs deliberately are not.

So this pins the equivalence while both exist. When `ctx.graph` is rehydrated and the list
verb goes (`a2kay-641.5`), this file goes with it.

It is also the test that records a REAL behaviour change. The old list verb derived an
entity's id from `frontmatter["id"] or path.stem`; the indexer derives it from the path
capture, canonicalized. For a folder `085` whose frontmatter says `85` the two disagreed,
and ADR 0032 says the folder wins — so moving the verb onto the index fixed a bug rather
than preserving one.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from a2kay.core import frontmatter_io
from a2kay.core.typed_errors import UnknownTypeError
from a2kay.routers.entity import EntityRouter
from a2kay.routers.graph import GraphRouter
from a2kay.services.graph_indexer import index_vault
from a2kay.services.validation import ValidationService
from tests._helpers import run
from tests.conftest import build_vault

if TYPE_CHECKING:
    from pathlib import Path


def _routers(tmp_path: Path) -> tuple[EntityRouter, GraphRouter, Path]:
    v = build_vault(tmp_path)
    validation = ValidationService(schemas=v.ontology.schemas, ref_resolver=v.graph)
    entity = EntityRouter(
        vault_root=v.layout.vault_root,
        ontology=v.ontology,
        validation=validation,
        graph=v.graph,
        instance=v.instance,
    )
    graph = GraphRouter(graph=v.graph, validation=validation, vault=v.layout.vault_root)
    return entity, graph, v.layout.vault_root


def test_the_two_verbs_return_the_same_rows(tmp_path: Path) -> None:
    entity, graph, _vault = _routers(tmp_path)
    for n in ("1", "2", "3"):
        run(entity.create(type_="project", id_=n, slug=f"p{n}", frontmatter={"title": f"P{n}"}))

    listed = run(entity.list_(type_="project", limit=50))
    queried = run(graph.query(type_="project", limit=50))

    assert {(i.uri, i.type, i.id, i.title, i.path) for i in listed.items} == {(i.uri, i.type, i.id, i.title, i.path) for i in queried.items}


def test_list_pages_in_path_order_and_its_cursor_resumes(tmp_path: Path) -> None:
    """Path order, because that is the order the filesystem walk produced and the order
    an already-issued cursor encodes."""
    entity, _graph, _vault = _routers(tmp_path)
    for n in ("1", "2", "3"):
        run(entity.create(type_="project", id_=n, slug=f"p{n}", frontmatter={"title": f"P{n}"}))

    first = run(entity.list_(type_="project", limit=2))
    assert [i.path for i in first.items] == sorted(i.path for i in first.items)
    assert first.next_cursor is not None

    second = run(entity.list_(type_="project", limit=2, cursor=first.next_cursor))
    assert second.items, "the cursor must resume, not run off the end"
    assert {i.uri for i in first.items}.isdisjoint({i.uri for i in second.items})
    assert [i.path for i in [*first.items, *second.items]] == sorted(i.path for i in [*first.items, *second.items])


def test_a_padded_folder_reports_the_folder_id_not_the_frontmatter_one(tmp_path: Path) -> None:
    """The behaviour change, recorded. ADR 0032: the folder path is identity."""
    entity, graph, vault = _routers(tmp_path)
    run(entity.create(type_="project", id_="7", slug="seven", frontmatter={"title": "Seven"}))
    # A folder whose frontmatter disagrees with its own path — what ADR 0032 arbitrates.
    stray = vault / "Projects" / "085-padded" / "README.md"
    stray.parent.mkdir(parents=True, exist_ok=True)
    frontmatter_io.write(stray, frontmatter_io.parse('---\nid: "85"\ntype: project\ntitle: Padded\n---\n'))
    index_vault(vault, entity._ontology.schemas, entity._graph)

    listed = {i.id for i in run(entity.list_(type_="project", limit=50)).items}
    queried = {i.id for i in run(graph.query(type_="project", limit=50)).items}

    assert listed == queried, "the two verbs must not disagree about an entity's id"
    assert "85" in listed, "canonical (unpadded) is the identity — 085 and 85 are one id"


def test_an_unregistered_type_is_an_error_not_an_empty_page(tmp_path: Path) -> None:
    """An empty page says 'none of those exist'. An unknown type is a caller mistake, and
    the verb has always said so."""
    entity, _graph, _vault = _routers(tmp_path)
    with pytest.raises(UnknownTypeError):
        run(entity.list_(type_="not_a_type", limit=5))
