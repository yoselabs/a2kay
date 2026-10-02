"""A full reindex drops the nodes of files that are gone (a2kay-0xf).

Found 2026-10-02: after the v2 conversion renamed seven decisions to options, the
long-lived graph kept the old decision nodes, so `graph doctor` reported 0 broken links
while a fresh index of the same vault found 13.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from tests._helpers import run
from tests._vault import init_and_build

if TYPE_CHECKING:
    from pathlib import Path


def _setup(tmp_path: Path):
    c = init_and_build("prune", vault_root=tmp_path / "v", config_root=tmp_path / "c", pack="kernel")
    target = run(c.entity_router.create(type_="research", slug="alpha", frontmatter={"title": "Alpha"}))
    run(c.entity_router.create(type_="research", slug="beta", frontmatter={"title": "Beta"}, body="See [[research/alpha]].\n"))
    return c, target


def test_reindex_drops_the_node_of_a_deleted_file_and_its_link_shows_broken(tmp_path: Path) -> None:
    c, target = _setup(tmp_path)
    (c.layout.vault_root / target.path).unlink()
    result = run(c.admin_router.reindex())
    assert result.nodes_after < result.nodes_before
    assert c.graph.get_node(target.uri) is None
    report = run(c.graph_router.doctor())
    assert [b.link_text for b in report.broken_refs] == ["research/alpha"]


def test_reindex_keeps_every_live_node(tmp_path: Path) -> None:
    c, _ = _setup(tmp_path)
    before = {n.uri for n in c.graph.all_nodes()}
    run(c.admin_router.reindex())
    assert {n.uri for n in c.graph.all_nodes()} == before
