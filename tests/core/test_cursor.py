"""A cursor is opaque, and a page does not move under a concurrent write.

The paginated verbs did ``start = int(cursor) if cursor else 0`` on caller text:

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

from a2kay.core.cursor import decode, decode_bound, encode, encode_bound
from a2kay.core.typed_errors import A2KayError
from a2kay.routers.graph import GraphRouter
from a2kay.services.validation import ValidationService
from tests._helpers import run
from tests.conftest import build_vault

if TYPE_CHECKING:
    from pathlib import Path

    from a2kay.routers.entity import EntityRouter


def test_a_cursor_round_trips() -> None:
    assert decode(encode("kay://entity/note/n3")) == "kay://entity/note/n3"


def test_no_cursor_means_the_first_page() -> None:
    assert decode(None) is None
    assert decode("") is None


@pytest.mark.parametrize("bad", ["3", "not-a-cursor", "k1.@@@", "k1.", "k9.aGk=", "🙂"])
def test_a_malformed_cursor_is_an_input_error(bad: str) -> None:
    with pytest.raises(A2KayError) as exc:
        decode(bad)
    assert exc.value.kind == "input"
    assert exc.value.code == "invalid_argument"


def _setup(tmp_path: Path, n: int) -> tuple[EntityRouter, GraphRouter]:
    v = build_vault(tmp_path, plugin="kernel")
    validation = ValidationService(schemas=v.ontology, ref_resolver=v.graph)
    entity = v.entity_router()
    graph = GraphRouter(graph=v.graph, validation=validation, vault=v.layout.vault_root)
    for i in range(1, n + 1):
        run(entity.create(type_="note", id_=f"n{i:02d}", title=f"N{i}"))
    return entity, graph


def test_paging_to_the_end_yields_every_row_once(tmp_path: Path) -> None:
    _entity, graph = _setup(tmp_path, 7)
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


def test_a_bound_cursor_round_trips_deflated() -> None:
    head = [f"project/{n}" for n in range(30)]
    cursor = encode_bound([1, 2.0, "", True, head], "kay://entity/project/7", "abcd1234")
    assert decode_bound(cursor, "abcd1234") == ([1, 2.0, "", True, head], "kay://entity/project/7")
    assert len(cursor) < 300


@pytest.mark.parametrize("bad", ["k2.eyJ2IjoxLCJ1IjoieCIsImYiOiJhYmNkMTIzNCJ9", "k3.@@@", "k3.aGVsbG8", "k3."])
def test_a_bound_cursor_from_another_build_or_corrupted_is_an_input_error(bad: str) -> None:
    with pytest.raises(A2KayError) as exc:
        decode_bound(bad, "abcd1234")
    assert exc.value.code == "invalid_argument"
