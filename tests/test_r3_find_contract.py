"""find's contract gaps from mcp-feedback r3 §3 (a2kay-p0h0.93, .95-.97)."""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING, Any

import pytest

from a2kay.core.typed_errors import AppError
from tests._vault import init_and_build

if TYPE_CHECKING:
    from pathlib import Path

    from a2kay.app import Components


def run(coro: Any) -> Any:
    return asyncio.run(coro)


@pytest.fixture
def c(tmp_path: Path) -> Components:
    comp = init_and_build("kay-demo", vault_root=tmp_path / "vault", config_root=tmp_path / "config", pack="k")
    for i in (1, 2, 10, 100):
        run(comp.entity_router.create(type_="project", id_=str(i), title=f"P{i}", fields={"tags": ["kept"]} if i < 10 else {}))
    return comp


def _refs(page: Any) -> list[str]:
    return [r.ref for r in page.items]


def test_where_takes_an_operator_map(c: Components) -> None:
    glued = run(c.graph_router.query(type_="project", where={"created>=": "2020-01"})).total
    nested = run(c.graph_router.query(type_="project", where={"created": {">=": "2020-01"}})).total
    assert nested == glued == 4


def test_where_null_means_missing_and_not_null_means_present(c: Components) -> None:
    missing = run(c.graph_router.query(type_="project", where={"tags": None}))
    present = run(c.graph_router.query(type_="project", where={"tags!=": None}))
    assert sorted(_refs(missing)) == ["project/10", "project/100"]
    assert sorted(_refs(present)) == ["project/1", "project/2"]


def test_a_negative_limit_is_refused(c: Components) -> None:
    with pytest.raises(AppError):
        run(c.graph_router.query(type_="project", limit=-1))


def test_numeric_ids_list_in_number_order(c: Components) -> None:
    assert _refs(run(c.graph_router.query(type_="project"))) == ["project/1", "project/2", "project/10", "project/100"]


def test_intro_stats_count_inline_items_apart_so_totals_reconcile(c: Components) -> None:
    run(c.entity_router.create(type_="company", id_="1", title="Acme"))
    employment = [{"company": "[[company/1|Acme]]", "role": "Analyst"}]
    run(c.entity_router.create(type_="person", title="Robin Vale", fields={"employment": employment}))
    stats = run(c.meta_router.intro(sections=["stats"])).stats
    every = run(c.graph_router.query(limit=0)).total
    assert stats.inline_items == 1
    assert stats.nodes_total + stats.inline_items == every
