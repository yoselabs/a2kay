"""A full reindex drops the nodes of files that are gone (a2kay-0xf).

Found 2026-10-02: after the v2 conversion renamed seven decisions to options, the
long-lived graph kept the old decision nodes, so `graph doctor` reported 0 broken links
while a fresh index of the same vault found 13.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from a2kay.core.sensitivity import FULL
from a2kay.core.uri import EntityURI
from a2kay.services.graph_store import Node
from tests._helpers import run
from tests._vault import init_and_build

if TYPE_CHECKING:
    from pathlib import Path

    from a2kay.app import Components


def _setup(tmp_path: Path) -> tuple[Components, EntityURI]:
    c = init_and_build("prune", vault_root=tmp_path / "v", config_root=tmp_path / "c", plugin="kernel")
    created = run(c.entity_router.create(type_="research", title="Alpha", body="Notes.\n"))
    run(c.entity_router.create(type_="research", title="Beta", body="See [[research/alpha]].\n"))
    type_, id_ = created.ref.split("/")
    return c, EntityURI(type=type_, id=id_)


def test_reindex_drops_the_node_of_a_deleted_file_and_its_link_shows_broken(tmp_path: Path) -> None:
    c, target = _setup(tmp_path)
    (c.layout.vault_root / c.entity_store.locate(target)).unlink()
    result = run(c.admin_router.reindex())
    assert result.nodes_after < result.nodes_before
    assert c.graph.get_node(str(target)) is None
    report = run(c.graph_router.doctor())
    assert [b.link_text for b in report.broken_refs] == ["research/alpha"]


def test_reindex_keeps_every_live_node(tmp_path: Path) -> None:
    c, _ = _setup(tmp_path)
    before = {n.uri for n in c.graph.all_nodes(visibility=FULL)}
    run(c.admin_router.reindex())
    assert {n.uri for n in c.graph.all_nodes(visibility=FULL)} == before


def test_reindex_drops_items_a_kind_no_longer_declares(tmp_path: Path) -> None:
    # The v2 conversion removed `statements` from kinds whose files remain: nothing
    # re-derives those items, and the sweep ran only for kinds that still had the field.
    c, target = _setup(tmp_path)
    stale = Node(uri="kay://entity/statement/0123abcd", type="statement", id="0123abcd", title="old", derived_from=str(target))
    c.graph.upsert_node(stale)
    run(c.admin_router.reindex())
    assert c.graph.get_node(stale.uri) is None
