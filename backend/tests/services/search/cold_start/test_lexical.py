from __future__ import annotations

import asyncio
import threading
from typing import TYPE_CHECKING

import pytest
from fastmcp import Client

from a2kay.core.sensitivity import FULL
from a2kay.serve import build_serve_server
from a2kay.services import indexes as indexes_module
from a2kay.services.search import embed
from a2kay.services.search.index import SearchStore
from a2kay.services.search.warm import make_search_warm_service
from tests._helpers import run
from tests._vault import init_and_build
from tests.services.search._warm_support import components, fake_documents, fake_vector, poll

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path

    from a2kay.core.schema import EntityType
    from a2kay.services.search.index import BuildStats

from tests.services.search.cold_start._helpers import _count, _counting, _create

_OLDER = "note/zephyr-notes"


def test_cold_lex_search_never_loads_the_model(tmp_path: Path) -> None:
    c = components(tmp_path)
    assert c.search.is_built() is False

    res = run(c.search_router.search(query="quorvex", mode="lex"))

    assert [h.ref for h in res.items] == [_OLDER]
    assert c.search.is_built() is True


def test_a_create_before_the_first_search_and_an_older_file_are_both_found(tmp_path: Path) -> None:
    c = components(tmp_path)
    _create(c, "21", "# Zephyr\nThe quorvex relay was also written through the verb.\n")

    refs = {h.ref for h in run(c.search_router.search(query="quorvex", mode="lex")).items}

    assert refs == {_OLDER, "project/21"}


def test_a_cold_search_does_not_rebuild_the_graph(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    c = components(tmp_path)
    graph_rebuilds = _counting(monkeypatch, indexes_module.GraphIndex, "walk")
    walks: list[object] = []
    monkeypatch.setattr(indexes_module, "index_vault", lambda *a, **k: walks.append(a))

    run(c.search_router.search(query="quorvex", mode="lex"))

    assert graph_rebuilds == []
    assert walks == []


def test_an_empty_vault_builds_once(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    c = init_and_build("kay-test", vault_root=tmp_path / "vault", config_root=tmp_path / "cfg", plugin="kernel")
    builds = _counting(monkeypatch, SearchStore, "build")

    run(c.search_router.search(query="nothing", mode="lex"))
    run(c.search_router.search(query="nothing", mode="lex"))

    assert len(builds) == 1


def test_a_different_marker_forces_a_rebuild(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    c = components(tmp_path)
    run(c.search_router.search(query="quorvex", mode="lex"))
    c.search._conn.execute("UPDATE search_meta SET value = 'some/other-model:768:1' WHERE key = 'built'")
    assert c.search.is_built() is False
    builds = _counting(monkeypatch, SearchStore, "build")

    run(c.search_router.search(query="quorvex", mode="lex"))

    assert len(builds) == 1
    assert c.search.is_built() is True


def test_a_create_never_embeds_and_the_backlog_fills_later(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    c = components(tmp_path)
    run(c.search_router.search(query="quorvex", mode="lex"))  # built, model never loaded

    _create(c, "22", "# Zephyr\nThe blarnvex scheduler.\n")

    pending = "SELECT count(*) FROM search_chunks WHERE file LIKE ? AND emb IS NULL"
    assert _count(c.search, pending, ["%22-p22%"]) > 0
    monkeypatch.setattr(embed, "embed_documents", fake_documents)
    assert c.search.embed_pending() > 0
    assert _count(c.search, "SELECT count(*) FROM search_chunks WHERE emb IS NULL") == 0


@pytest.mark.usefixtures("fake_model")
def test_unembedded_rows_are_skipped_by_vec_and_found_by_lex(tmp_path: Path) -> None:
    c = components(tmp_path)
    c.search.build(c.layout.vault_root, c.ontology.schemas)

    assert c.search.vec(fake_vector("quorvex"), 10, visibility=FULL) == []
    assert c.search.lex("quorvex", 10, visibility=FULL)
    hybrid = run(c.search_router.search(query="quorvex")).items
    assert [h.ref for h in hybrid] == [_OLDER]

    c.search.embed_pending()
    assert c.search.vec(fake_vector("quorvex"), 10, visibility=FULL)


@pytest.mark.usefixtures("fake_model")
def test_the_warm_service_builds_and_drains_the_backlog(tmp_path: Path) -> None:
    c = components(tmp_path)
    service = make_search_warm_service(c, settle=0.0, tick=0.01)

    async def _drive() -> None:
        task = asyncio.create_task(service(None))
        try:
            await poll(lambda: c.search.is_built() and not c.search.pending(1))
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    run(_drive())

    assert c.search.is_built() is True
    assert _count(c.search, "SELECT count(*) FROM search_chunks WHERE emb IS NULL") == 0


@pytest.fixture
def blocked_build(monkeypatch: pytest.MonkeyPatch) -> Iterator[tuple[threading.Event, threading.Event]]:
    """``SearchStore.build`` that signals it started and waits to be released."""
    started, release = threading.Event(), threading.Event()
    original = SearchStore.build

    def build(self: SearchStore, vault: Path, schemas: dict[str, EntityType]) -> BuildStats:
        started.set()
        release.wait(timeout=30)
        return original(self, vault, schemas)

    monkeypatch.setattr(SearchStore, "build", build)
    yield started, release
    release.set()


def test_serve_is_ready_before_the_index_is(tmp_path: Path, blocked_build: tuple[threading.Event, threading.Event]) -> None:
    started, release = blocked_build
    c = components(tmp_path)
    server = build_serve_server(c)

    async def _drive() -> bool:
        async with Client(server) as client:
            await asyncio.to_thread(started.wait, 30)
            await client.call_tool("find", {"limit": 1})
            built_while_serving = c.search.is_built()
            release.set()
            return built_while_serving

    assert run(_drive()) is False


def test_another_verb_completes_while_a_cold_search_builds(tmp_path: Path, blocked_build: tuple[threading.Event, threading.Event]) -> None:
    started, release = blocked_build
    c = components(tmp_path)

    async def _drive() -> tuple[bool, list[str]]:
        search = asyncio.create_task(c.search_router.search(query="quorvex", mode="lex"))
        await asyncio.to_thread(started.wait, 30)
        await c.graph_router.query(limit=1)
        search_was_running = not search.done()
        release.set()
        return search_was_running, [h.ref for h in (await search).items]

    search_was_running, refs = run(_drive())

    assert search_was_running is True
    assert refs == [_OLDER]
