"""find's contract gaps from mcp-feedback r3 §3 (a2kay-p0h0.93, .95-.97)."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import pytest

from tests._helpers import run
from tests._vault import init_and_build

if TYPE_CHECKING:
    from pathlib import Path

    from a2kay.app import Components


@pytest.fixture
def c(tmp_path: Path) -> Components:
    comp = init_and_build("kay-demo", vault_root=tmp_path / "vault", config_root=tmp_path / "config", plugin="numbered")
    for i in (1, 2, 10, 100):
        run(
            comp.entity_router.create(
                type_="project", id_=str(i), title=f"P{i}", fields={"tags": ["kept"]} if i < 10 else {}, body="Notes.\n"
            )
        )
    return comp


def _refs(page: Any) -> list[str]:
    return [r.ref for r in page.items]


def test_where_takes_an_operator_map(c: Components) -> None:
    glued = run(c.graph_router.query(type_="project", where={"created>=": "2020-01"})).total
    nested = run(c.graph_router.query(type_="project", where={"created": {">=": "2020-01"}})).total
    assert nested == glued == 4


def test_intro_stats_count_inline_items_apart_so_totals_reconcile(c: Components) -> None:
    run(c.entity_router.create(type_="company", id_="1", title="Acme"))
    employment = [{"company": "[[company/1|Acme]]", "role": "Analyst"}]
    run(c.entity_router.create(type_="person", title="Robin Vale", fields={"employment": employment}))
    stats = run(c.meta_router.intro(sections=["stats"])).stats
    every = run(c.graph_router.query(limit=0)).total
    assert stats is not None
    assert stats.inline_items == 1
    assert stats.nodes_total + stats.inline_items == every
