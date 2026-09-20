"""A cursor is opaque, and a page does not move under a concurrent write.

Both paginated verbs did ``start = int(cursor) if cursor else 0`` on caller text:

- A non-numeric cursor raised a bare ``ValueError``, which reaches the wire as
  ``kind="bug"`` — a 500 for what is an input mistake.
- Both were OFFSET cursors, so any write between two pages shifts every row under
  an open cursor: a row inserted before the window makes page 2 repeat an item
  from page 1 and drop one off the end.

``page_tsv.Page`` documents ``next_cursor`` as "an opaque agent-only string —
never parsed or interpreted; tools mint it, agents echo it back", so changing what
is inside one is contract-safe by the shelf's own words.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from a2kay.core.cursor import decode, encode
from a2kay.core.typed_errors import ValidationError
from a2kay.routers.entity import EntityRouter
from a2kay.routers.graph import GraphRouter
from a2kay.services.validation import ValidationService
from tests._helpers import run
from tests.conftest import build_vault

if TYPE_CHECKING:
    from pathlib import Path


def test_a_cursor_round_trips() -> None:
    assert decode(encode("kay://entity/note/n3")) == "kay://entity/note/n3"


def test_no_cursor_means_the_first_page() -> None:
    assert decode(None) is None
    assert decode("") is None


@pytest.mark.parametrize("bad", ["3", "not-a-cursor", "k1.@@@", "k1.", "k9.aGk=", "🙂"])
def test_a_malformed_cursor_is_an_input_error(bad: str) -> None:
    with pytest.raises(ValidationError) as exc:
        decode(bad)
    assert exc.value.kind == "input"
    assert exc.value.details["reason"] == "bad_cursor"


def _setup(tmp_path: Path, n: int) -> tuple[EntityRouter, GraphRouter]:
    v = build_vault(tmp_path, pack="kernel")
    validation = ValidationService(schemas=v.ontology.schemas, ref_resolver=v.graph)
    entity = EntityRouter(vault_root=v.layout.vault_root, ontology=v.ontology, validation=validation, graph=v.graph, instance="kay-test")
    graph = GraphRouter(graph=v.graph, validation=validation, vault=v.layout.vault_root)
    for i in range(1, n + 1):
        run(entity.create(type_="note", id_=f"n{i:02d}", slug=f"n{i:02d}", frontmatter={"title": f"N{i}"}))
    return entity, graph


def test_graph_query_rejects_a_malformed_cursor(tmp_path: Path) -> None:
    _entity, graph = _setup(tmp_path, 2)
    with pytest.raises(ValidationError) as exc:
        run(graph.query(type_="note", cursor="not-a-cursor"))
    assert exc.value.kind == "input"


def test_entity_list_rejects_a_malformed_cursor(tmp_path: Path) -> None:
    entity, _graph = _setup(tmp_path, 2)
    with pytest.raises(ValidationError) as exc:
        run(entity.list_(type_="note", cursor="not-a-cursor"))
    assert exc.value.kind == "input"


def test_graph_query_pages_are_stable_across_an_interleaved_write(tmp_path: Path) -> None:
    entity, graph = _setup(tmp_path, 6)
    first = run(graph.query(type_="note", limit=3))
    assert [i.id for i in first.items] == ["n01", "n02", "n03"]

    # A row that sorts BEFORE the open cursor — exactly what shifts an offset.
    run(entity.create(type_="note", id_="n00", slug="n00", frontmatter={"title": "N0"}))

    second = run(graph.query(type_="note", limit=3, cursor=first.next_cursor))
    assert [i.id for i in second.items] == ["n04", "n05", "n06"]


def test_entity_list_pages_are_stable_across_an_interleaved_write(tmp_path: Path) -> None:
    entity, _graph = _setup(tmp_path, 6)
    first = run(entity.list_(type_="note", limit=3))
    assert [i.id for i in first.items] == ["n01", "n02", "n03"]

    run(entity.create(type_="note", id_="n00", slug="n00", frontmatter={"title": "N0"}))

    second = run(entity.list_(type_="note", limit=3, cursor=first.next_cursor))
    assert [i.id for i in second.items] == ["n04", "n05", "n06"]


def test_paging_to_the_end_yields_every_row_once(tmp_path: Path) -> None:
    entity, graph = _setup(tmp_path, 7)
    seen: list[str] = []
    cursor: str | None = None
    while True:
        page = run(graph.query(type_="note", limit=2, cursor=cursor))
        seen.extend(i.id for i in page.items)
        cursor = page.next_cursor
        if cursor is None:
            break
    assert seen == sorted(seen)
    assert len(seen) == len(set(seen)) == 7

    seen_files: list[str] = []
    cursor = None
    while True:
        page = run(entity.list_(type_="note", limit=2, cursor=cursor))
        seen_files.extend(i.id for i in page.items)
        cursor = page.next_cursor
        if cursor is None:
            break
    assert len(seen_files) == len(set(seen_files)) == 7
