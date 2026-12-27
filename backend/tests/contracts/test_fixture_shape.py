"""The cold vault still has its traps (guards the guard, 09-benchmark §4.4 sketch 3).

A question that passes because the fixture lost the shape that made it hard proves
nothing. Each check reads what went to disk or into the graph, not only the Manifest.
"""

from __future__ import annotations

import datetime as dt
from typing import TYPE_CHECKING

import pytest

from a2kay.core.files import frontmatter_io
from a2kay.core.sensitivity import FULL
from tests.coldvault import build_cold_vault, tree_hash

if TYPE_CHECKING:
    from pathlib import Path

    from tests.contracts.conftest import ColdServer

pytestmark = pytest.mark.xdist_group("coldvault")


def _frontmatter(cold: ColdServer, ref: str) -> dict[str, object]:
    return dict(frontmatter_io.read(cold.root / cold.manifest.entities[ref].path).frontmatter)


def test_every_entity_is_a_graph_node(cold: ColdServer) -> None:
    nodes = {f"{n.type}/{n.id}" for n in cold.components.graph.all_nodes(visibility=FULL) if n.derived_from is None}
    assert nodes == set(cold.manifest.entities), "the server refused or invented entities"


def test_volume_and_status_traps(cold: ColdServer) -> None:
    m = cold.manifest
    assert len(m.of_type("project")) == 112
    assert m.count("project", status="active") >= 90  # C5: mostly `active`
    assert len(m.of_type("conversation")) == 140
    assert m.omitted("inbox", "status") >= 40  # W3: the default `new` is never written


def test_long_project_body(cold: ColdServer) -> None:
    body = cold.manifest.entities["project/55"].body
    assert len(body) > 85_000  # Q4
    assert body.count("\n## ") == 40


def test_renumbered_alias_decoy(cold: ColdServer) -> None:
    m = cold.manifest
    assert m.alias_of("R189") == ["research/126"]  # C1: not research/189
    assert "research/189" in m.entities
    assert m.entities["research/126"].body.startswith("# R189:")


def test_unquoted_decision_dates_reach_disk_as_dates(cold: ColdServer) -> None:
    dates = [_frontmatter(cold, e.ref).get("date") for e in cold.manifest.of_type("decision")]
    assert sum(isinstance(d, dt.date) for d in dates) >= 20
    assert sum(isinstance(d, str) for d in dates) >= 10


def test_one_migration_stamp(cold: ColdServer) -> None:
    stamps = {str(_frontmatter(cold, ref)["created"]) for ref in cold.manifest.entities}
    assert len(stamps) == 1  # C4: system time says nothing about domain time


def test_untriaged_order_is_not_uri_order(cold: ColdServer) -> None:
    oldest = cold.manifest.roles["oldest_untriaged"]
    by_uri = sorted(cold.manifest.roles["untriaged"], key=lambda ref: f"kay://entity/{ref}")
    assert len(oldest) == 5
    assert oldest != by_uri[:5], "text order would answer the sort question by accident"


def test_robin_calls_include_long_transcripts(cold: ColdServer) -> None:
    calls = [cold.manifest.entities[ref] for ref in cold.manifest.roles["robin_calls"]]
    assert len(calls) == 5
    assert sum(len(c.body) > 12_000 for c in calls) == 2  # S1: past a search hit cap


def test_sensitive_set_is_marked_and_canaried(cold: ColdServer) -> None:
    m = cold.manifest
    sensitive = [m.entities[ref] for ref in m.sensitive_refs]
    assert len(sensitive) == 1 + 2 + 30 + 6  # project, registers, items, sources
    assert all(_frontmatter(cold, e.ref).get("sensitivity") == "restricted" for e in sensitive)
    assert all(m.canaries_in(e.body) for e in sensitive)
    newest = max(m.entities.values(), key=lambda e: (cold.root / e.path).stat().st_mtime)
    assert newest.sensitive, "O3: a naive `recent` must surface the sensitive sources first"
    latest = max(m.entities.values(), key=lambda e: str(_frontmatter(cold, e.ref)["updated"]))
    assert latest.sensitive, "O3: so must one ordered by the graph's `updated` stamp"


def test_canaries_stay_inside_the_sensitive_set(cold: ColdServer) -> None:
    m = cold.manifest
    stray = {e.ref for e in m.entities.values() if not e.sensitive and e.ref != "person/17" and m.canaries_in(e.body)}
    assert not stray


def test_deterministic(tmp_path: Path) -> None:
    a, b = tmp_path / "a", tmp_path / "b"
    build_cold_vault(a)
    build_cold_vault(b)
    assert tree_hash(a) == tree_hash(b)
