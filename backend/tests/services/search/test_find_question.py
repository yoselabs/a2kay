"""A question is one ranking; a lookup keeps its tiers (find-one-ranking).

A question's `text` and `related` entities are fused and reranked together, so a long note that
holds every word somewhere no longer outranks a short note that answers it. The head is ranked on
the first page and carried in the cursor. The index is cold and the reranker is a stub, as in
``test_find_fuzzy_tier``; a test that wants an order sets its own ``rerank.score``.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from a2kay.services.search import rerank
from tests._helpers import as_str, run, walk_pages
from tests._vault import init_and_build

if TYPE_CHECKING:
    from collections.abc import Sequence
    from pathlib import Path

    from a2kay.app import Components
    from a2kay.wire.models import FindPage


@pytest.fixture
def c(tmp_path: Path) -> Components:
    return init_and_build("kay-demo", vault_root=tmp_path / "vault", config_root=tmp_path / "config", plugin="numbered")


def _rows(page: FindPage) -> list[tuple[str, str | None]]:
    return [(row.ref, row.match) for row in page.items]


def _counting(monkeypatch: pytest.MonkeyPatch, prefer: str = "") -> list[int]:
    calls: list[int] = []

    def score(_question: str, passages: Sequence[str], _model: str = rerank.DEFAULT) -> list[float]:
        calls.append(len(passages))
        return [1.0 if prefer and prefer in p else 0.1 for p in passages]

    monkeypatch.setattr(rerank, "score", score)
    return calls


#: A long register that holds every word of the question, each in a different section.
_SOUP = "".join(
    f"## Part {n}\n\n{word} appears here among unrelated notes about budgets and travel.\n\n"
    for n, word in enumerate(["format", "costs", "model", "fewest", "tokens"])
)


def test_a_long_note_holding_every_word_does_not_bury_the_answer(c: Components, monkeypatch: pytest.MonkeyPatch) -> None:
    _counting(monkeypatch, prefer="tokenizer")
    run(c.entity_router.create(type_="inbox", id_="1", title="Register", body=_SOUP))
    body = "TSV beat JSON on tokenizer cost for lists."
    run(c.entity_router.create(type_="inbox", id_="2", title="Serialization benchmark", body=body))
    page = run(c.graph_router.query(text="which format costs the model fewest tokens"))
    assert _rows(page)[:2] == [("inbox/2", "related"), ("inbox/1", "text")]
    assert page.total == 1
    assert page.related == 1


def test_name_rows_stay_first_in_a_question(c: Components, monkeypatch: pytest.MonkeyPatch) -> None:
    _counting(monkeypatch, prefer="pool")
    run(c.entity_router.create(type_="inbox", id_="1", title="Connection pool", body="See the sizing notes."))
    run(c.entity_router.create(type_="inbox", id_="2", title="Sizing", body="The connection pool holds twenty."))
    assert _rows(run(c.graph_router.query(text="connection pool")))[0] == ("inbox/1", "name")


@pytest.mark.parametrize("limit", [1, 2, 3, 10])
def test_a_question_is_reranked_once_and_walks_the_same_rows_at_any_limit(
    c: Components, monkeypatch: pytest.MonkeyPatch, limit: int
) -> None:
    calls = _counting(monkeypatch, prefer="Fridays")
    for i in range(1, 4):
        run(c.entity_router.create(type_="inbox", id_=str(i), title=f"Sizing {i}", body="The connection pool holds twenty."))
    for i in range(4, 6):
        run(c.entity_router.create(type_="inbox", id_=str(i), title=f"Rota {i}", body="Who cleans the pool on Fridays."))
    rows = walk_pages(lambda cursor: run(c.graph_router.query(text="connection pool", limit=limit, cursor=cursor)), limit=limit)
    assert len(calls) == 1
    refs = [as_str(r["ref"]) for r in rows]
    assert sorted(refs) == [f"inbox/{i}" for i in range(1, 6)]
    # The reranker preferred them over the text rows; a page of two that would hold no text row gives its last slot to one (a2kay-e20a).
    assert set(refs[: 1 if limit == 2 else 2]) <= {"inbox/4", "inbox/5"}
    assert limit != 2 or refs[1] in {"inbox/1", "inbox/2", "inbox/3"}
    assert [r["match"] for r in rows].count("text") == 3


def test_a_lookup_keeps_its_tiers_and_never_reranks(c: Components, monkeypatch: pytest.MonkeyPatch) -> None:
    calls = _counting(monkeypatch)
    run(c.entity_router.create(type_="inbox", id_="1", title="Kickoff", body="Fabrikam joined the call. R-204 is open."))
    run(c.entity_router.create(type_="inbox", id_="2", title="Partner call", body="A partner joined the call."))
    for text in ("Fabrikam", "R-204"):
        page = run(c.graph_router.query(text=text))
        assert _rows(page) == [("inbox/1", "text")]
    assert calls == []


def test_find_returns_ten_rows_by_default(c: Components) -> None:
    for i in range(1, 13):
        run(c.entity_router.create(type_="inbox", id_=str(i), title=f"Note {i}", body="Fabrikam."))
    page = run(c.graph_router.query(text="Fabrikam"))
    assert len(page.items) == 10
    assert page.total == 12
