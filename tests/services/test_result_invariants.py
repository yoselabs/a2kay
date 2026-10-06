"""Relations between the fields of one response (docs/research/result-aggregation-audit.md).

Each test asserts a relation, not a value: a count agrees with the rows it describes, under
the principal that asked. The CLI sees everything; ``mcp:test`` is an agent's view.
"""

from __future__ import annotations

from contextlib import nullcontext
from typing import TYPE_CHECKING

import pytest

from a2kay.core.call_context import Call, entered
from tests._helpers import run
from tests._vault import init_and_build
from tests.sensitivity._rig import build as build_rig

if TYPE_CHECKING:
    from pathlib import Path

    from a2kay.app import Components

MCP = Call(principal="mcp:test")


@pytest.fixture
def c(tmp_path: Path) -> Components:
    return init_and_build("kay-demo", vault_root=tmp_path / "vault", config_root=tmp_path / "config", pack="k")


def _children_counted(link_counts: dict[str, int] | None) -> int:
    return sum(n for key, n in (link_counts or {}).items() if key.startswith("in:") and key.endswith(":contained_in"))


# --- read: child counts (R7) ---------------------------------------------------------------


@pytest.mark.parametrize("level", ["restricted", "private"])
def test_read_counts_the_children_find_lists(tmp_path: Path, level: str) -> None:
    """``read.link_counts``, ``find(parent)`` and the row's ``children`` count one set (D7)."""
    rig = build_rig(tmp_path)
    e, g = rig.c.entity_router, rig.c.graph_router
    normal = rig.refs["normal"]
    run(e.create(type_="decision", title="Hidden call", parent=normal, fields={"sensitivity": level}, body="x\n"))
    with entered(MCP):
        read = run(e.read(ref=normal))
        listed = run(g.query(parent=normal, transitive=False))
        row = next(r for r in run(g.query(type_="project")).items if r.ref == normal)
    assert _children_counted(read.link_counts) == listed.total == row.children == 2


def test_the_cli_counts_every_child(tmp_path: Path) -> None:
    rig = build_rig(tmp_path)
    e, g = rig.c.entity_router, rig.c.graph_router
    normal = rig.refs["normal"]
    run(e.create(type_="decision", title="Hidden call", parent=normal, fields={"sensitivity": "restricted"}, body="x\n"))
    read = run(e.read(ref=normal))
    listed = run(g.query(parent=normal, transitive=False))
    assert _children_counted(read.link_counts) == listed.total == 3


# --- intro: stats (R6, R8) -----------------------------------------------------------------


def test_intro_stats_partition_the_entities(c: Components) -> None:
    """What the agent is shown plus what it is told is withheld is what the CLI counts."""
    run(c.entity_router.create(type_="company", id_="12", title="Acme"))
    run(
        c.entity_router.create(
            type_="person",
            id_="5",
            title="Robin",
            fields={"sensitivity": "private", "employment": [{"company": "[[company/12]]", "role": "Engineer"}]},
        )
    )
    full = run(c.meta_router.intro(sections=["stats"])).stats
    with entered(MCP):
        agent = run(c.meta_router.intro(sections=["stats"])).stats
    assert full is not None
    assert agent is not None
    assert agent.nodes_total + sum((agent.sensitive or {}).values()) == full.nodes_total == 2


def test_intro_broken_refs_count_the_listing(tmp_path: Path) -> None:
    """A broken link written by an entity the caller cannot see is not counted (D7)."""
    rig = build_rig(tmp_path)
    run(rig.c.entity_router.create(type_="note", title="Secret", fields={"sensitivity": "restricted"}, body="See [[Nowhere Inc]].\n"))
    run(rig.c.entity_router.create(type_="note", title="Open", body="See [[Elsewhere Ltd]].\n"))
    counted: dict[str, int] = {}
    for name, scope in (("cli", nullcontext()), ("mcp", entered(MCP))):
        with scope:
            stats = run(rig.c.meta_router.intro(sections=["stats"])).stats
            listed = run(rig.c.graph_router.broken_refs())
        assert stats is not None
        assert stats.broken_refs == len(listed)
        counted[name] = stats.broken_refs
    assert counted == {"cli": 2, "mcp": 1}
