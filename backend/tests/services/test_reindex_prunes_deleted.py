"""A full reindex drops the nodes of files that are gone (a2kay-0xf).

Found 2026-10-02: after the v2 conversion renamed seven decisions to options, the
long-lived graph kept the old decision nodes, so `graph doctor` reported 0 broken links
while a fresh index of the same vault found 13.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from a2kay.core.sensitivity import FULL
from a2kay.core.uri import EntityURI
from a2kay.services import indexes
from a2kay.services.graph.store import Node
from tests._helpers import as_int, run
from tests._vault import init_and_build

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable
    from contextlib import AbstractAsyncContextManager
    from pathlib import Path

    import pytest

    from a2kay.app import Components


type _Hold = Callable[[], AbstractAsyncContextManager[object]]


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


def test_a_write_landing_between_the_slices_of_a_reindex_survives_it(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # The reindex gives the write guard back between slices, and an agent's write lands there, after the
    # first slice of the one pass that rebuilds both models. It is not pruned by the end of the pass, and a
    # file deleted before the pass is.
    c, target = _setup(tmp_path)
    run(c.retrieval.ensure_search(c.write_scope.guard))  # a built index is refreshed file by file
    run(c.entity_router.create(type_="research", title="Gone", body="Soon deleted.\n"))
    (c.layout.vault_root / c.entity_store.locate(EntityURI(type="research", id="gone"))).unlink()
    real = indexes.run_sliced
    written: list[str] = []

    async def agent_writes_after_the_first_slice[T](
        items: Iterable[T], work: Callable[[T], None], *, hold: _Hold | None = None, budget: float | None = None
    ) -> None:
        if hold is None:
            await real(items, work, hold=hold, budget=budget)
            return
        first, *rest = list(items)
        await real([first], work, hold=hold, budget=0)
        title = f"Written{len(written)}"
        written.append(title)
        await c.entity_router.create(type_="research", title=title, body=f"{title} lands between slices.\n")
        await real(rest, work, hold=hold, budget=0)

    monkeypatch.setattr(indexes, "run_sliced", agent_writes_after_the_first_slice)

    run(c.admin_router.reindex())

    assert len(written) == 1
    for title in written:
        assert c.graph.get_node(f"kay://entity/research/{title.lower()}") is not None
        assert c.search.lex(title, 5, visibility=FULL)
    assert c.graph.get_node(str(target)) is not None
    assert c.graph.get_node("kay://entity/research/gone") is None


def test_a_child_moved_out_of_a_container_marked_by_hand_takes_the_level_of_where_it_went(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # A hand edit marks a project restricted; the reindex's pass finds it, and the level it found for the
    # project's option waits for the end of the pass to reach the search rows. An agent moves the option to an
    # unmarked project meanwhile: its rows must end with the level of where it went, not of where it was.
    c = init_and_build("moved", vault_root=tmp_path / "v", config_root=tmp_path / "c", plugin="kernel")
    marked = run(c.entity_router.create(type_="project", title="Alpha", body="Marked later.\n")).ref
    other = run(c.entity_router.create(type_="project", title="Beta", body="Never marked.\n")).ref
    made = c.entity_router.create(type_="option", title="Pick", fields={"source_lost": "fictional"}, parent=marked, body="Kept.\n")
    option = run(made).ref
    run(c.retrieval.ensure_search(c.write_scope.guard))
    file = c.layout.vault_root / c.entity_store.locate(EntityURI(type="project", id=marked.split("/")[1]))
    file.write_text(file.read_text(encoding="utf-8").replace("\n---\n", "\nsensitivity: restricted\n---\n", 1), encoding="utf-8")
    real = indexes.run_sliced
    moved: list[bool] = []
    held: list[bool] = []

    async def move_after_the_search_rows[T](
        items: Iterable[T], work: Callable[[T], None], *, hold: _Hold | None = None, budget: float | None = None
    ) -> None:
        await real(items, work, hold=hold, budget=budget)
        if hold is not None:
            held.append(True)
        if len(held) == 1 and not moved:  # the rows are in; the levels wait for the end of the pass
            moved.append(True)
            version = (await c.entity_router.read(ref=option, section="*")).meta.version
            await c.entity_router.update(ref=option, version=version, parent=other)

    monkeypatch.setattr(indexes, "run_sliced", move_after_the_search_rows)

    run(c.admin_router.reindex())

    assert moved
    node = c.graph.get_node(f"kay://entity/{option}")
    assert node is not None
    assert node.sensitivity_eff == 0
    levels = {str(r[0]): as_int(r[1]) for r in c.search._rows("SELECT node_uri, sens FROM search_chunks")}
    assert levels[f"kay://entity/{option}"] == 0
    assert levels[f"kay://entity/{marked}"] == 2
