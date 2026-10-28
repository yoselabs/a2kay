"""Search cold start: a lexical build that never loads the model (search-cold-start).

Not marked ``model``: every test here replaces the embedder, either with one that raises
(proving the path never reaches it) or with a deterministic fake. A test that let the real
model load would pass whether or not the cold path touched it.
"""

from __future__ import annotations

import asyncio
import hashlib
import itertools
import logging
import sqlite3
import threading
from typing import TYPE_CHECKING, Any, ClassVar

import pytest
from fastmcp import Client

from a2kay.app import build_components
from a2kay.core.sensitivity import FULL
from a2kay.serve import build_serve_server
from a2kay.services import indexes as indexes_module
from a2kay.services import search_warm
from a2kay.services.find_gate import FindGate
from a2kay.services.search import embed, rerank
from a2kay.services.search.index import SearchStore
from a2kay.services.search_warm import make_search_warm_service
from tests._helpers import run
from tests._vault import init_and_build, init_plugin_vault, install_fixture_kinds

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator
    from pathlib import Path

    from a2kay.app import Components


#: The real functions, taken before the autouse fixture replaces them: one test drives them over a counting fake model.
_REAL_EMBED_DOCUMENTS, _REAL_EMBED_QUERY = embed.embed_documents, embed.embed_query


class _FakeLlama:
    """What ``llama_cpp.Llama`` is to the embedder: loads are counted, a vocab-only load apart (no weights)."""

    loads: ClassVar[list[int]] = []

    def __init__(self, **kwargs: Any) -> None:
        if not kwargs.get("vocab_only"):
            self.loads.append(1)

    def tokenize(self, text: bytes, add_bos: bool = True) -> list[int]:  # noqa: FBT002 — llama_cpp's signature
        return list(range(min(len(text), 8)))

    def embed(self, texts: list[str], normalize: bool = True) -> list[list[float]]:  # noqa: FBT002
        return [[0.1] * embed.EMBED_DIM for _ in texts]


def _no_model(*_args: object, **_kwargs: object) -> Any:
    msg = "the embedding model must not load on this path"
    raise AssertionError(msg)


def _fake_vector(text: str) -> list[float]:
    digest = hashlib.sha256(text.encode()).digest()
    return [digest[i % len(digest)] / 255.0 for i in range(embed.EMBED_DIM)]


def _fake_documents(texts: list[str]) -> list[list[float]]:
    return [_fake_vector(t) for t in texts]


@pytest.fixture(autouse=True)
def no_model(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(embed, "embed_documents", _no_model)
    monkeypatch.setattr(embed, "embed_query", _no_model)


@pytest.fixture
def fake_model(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(embed, "embed_documents", _fake_documents)
    monkeypatch.setattr(embed, "embed_query", _fake_vector)


def _components(tmp_path: Path) -> Components:
    vault, config = tmp_path / "vault", tmp_path / "cfg"
    layout = init_plugin_vault("kay-test", vault_root=vault, config_root=config, plugin="numbered")
    install_fixture_kinds(layout.ontology_dir)
    notes = layout.vault_root / "Notes"
    notes.mkdir(parents=True, exist_ok=True)
    # Written by hand before the process started: the older file a cold build must still find.
    (notes / "zephyr-notes.md").write_text(
        "---\ntype: note\ntitle: Zephyr notes\n---\n# Zephyr\nThe quorvex relay predates every entity.\n", encoding="utf-8"
    )
    return build_components("kay-test", vault_root=vault, config_root=config)


#: The hand-written note every vault here starts with.
_OLDER = "note/zephyr-notes"


def _create(c: Components, id_: str, body: str) -> None:
    run(c.entity_router.create(type_="project", id_=id_, title=f"P{id_}", body=body))


def _count(store: SearchStore, sql: str, params: list[object] | None = None) -> int:
    row = store._conn.execute(sql, params or []).fetchone()
    assert row is not None
    return int(row[0])


def _counting(monkeypatch: pytest.MonkeyPatch, cls: type, name: str) -> list[int]:
    calls: list[int] = []
    original = getattr(cls, name)

    def wrapper(self: object, *args: object, **kwargs: object) -> object:
        calls.append(1)
        return original(self, *args, **kwargs)

    monkeypatch.setattr(cls, name, wrapper)
    return calls


# 1 ---------------------------------------------------------------------------


def test_cold_lex_search_never_loads_the_model(tmp_path: Path) -> None:
    c = _components(tmp_path)
    assert c.search.is_built() is False

    res = run(c.search_router.search(query="quorvex", mode="lex"))

    assert [h.ref for h in res.items] == [_OLDER]
    assert c.search.is_built() is True


# 2 ---------------------------------------------------------------------------


def test_a_create_before_the_first_search_and_an_older_file_are_both_found(tmp_path: Path) -> None:
    c = _components(tmp_path)
    _create(c, "21", "# Zephyr\nThe quorvex relay was also written through the verb.\n")

    refs = {h.ref for h in run(c.search_router.search(query="quorvex", mode="lex")).items}

    assert refs == {_OLDER, "project/21"}


# 3 ---------------------------------------------------------------------------


def test_a_cold_search_does_not_rebuild_the_graph(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    c = _components(tmp_path)
    graph_rebuilds = _counting(monkeypatch, indexes_module.GraphIndex, "walk")
    walks: list[object] = []
    monkeypatch.setattr(indexes_module, "index_vault", lambda *a, **k: walks.append(a))

    run(c.search_router.search(query="quorvex", mode="lex"))

    assert graph_rebuilds == []
    assert walks == []


# 4 ---------------------------------------------------------------------------


def test_an_empty_vault_builds_once(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    c = init_and_build("kay-test", vault_root=tmp_path / "vault", config_root=tmp_path / "cfg", plugin="kernel")
    builds = _counting(monkeypatch, SearchStore, "build")

    run(c.search_router.search(query="nothing", mode="lex"))
    run(c.search_router.search(query="nothing", mode="lex"))

    assert len(builds) == 1


# 5 ---------------------------------------------------------------------------


def test_a_different_marker_forces_a_rebuild(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    c = _components(tmp_path)
    run(c.search_router.search(query="quorvex", mode="lex"))
    c.search._conn.execute("UPDATE search_meta SET value = 'some/other-model:768:1' WHERE key = 'built'")
    assert c.search.is_built() is False
    builds = _counting(monkeypatch, SearchStore, "build")

    run(c.search_router.search(query="quorvex", mode="lex"))

    assert len(builds) == 1
    assert c.search.is_built() is True


# 6 ---------------------------------------------------------------------------


def test_a_create_never_embeds_and_the_backlog_fills_later(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    c = _components(tmp_path)
    run(c.search_router.search(query="quorvex", mode="lex"))  # built, model never loaded

    _create(c, "22", "# Zephyr\nThe blarnvex scheduler.\n")

    pending = "SELECT count(*) FROM search_chunks WHERE file LIKE ? AND emb IS NULL"
    assert _count(c.search, pending, ["%22-p22%"]) > 0
    monkeypatch.setattr(embed, "embed_documents", _fake_documents)
    assert c.search.embed_pending() > 0
    assert _count(c.search, "SELECT count(*) FROM search_chunks WHERE emb IS NULL") == 0


# 7 ---------------------------------------------------------------------------


@pytest.mark.usefixtures("fake_model")
def test_unembedded_rows_are_skipped_by_vec_and_found_by_lex(tmp_path: Path) -> None:
    c = _components(tmp_path)
    c.search.build(c.layout.vault_root, c.ontology.schemas)

    assert c.search.vec(_fake_vector("quorvex"), 10, visibility=FULL) == []
    assert c.search.lex("quorvex", 10, visibility=FULL)
    hybrid = run(c.search_router.search(query="quorvex")).items
    assert [h.ref for h in hybrid] == [_OLDER]

    c.search.embed_pending()
    assert c.search.vec(_fake_vector("quorvex"), 10, visibility=FULL)


# 8 ---------------------------------------------------------------------------


@pytest.mark.usefixtures("fake_model")
def test_the_warm_service_builds_and_drains_the_backlog(tmp_path: Path) -> None:
    c = _components(tmp_path)
    service = make_search_warm_service(c, settle=0.0, tick=0.01)

    async def _drive() -> None:
        task = asyncio.create_task(service(None))
        try:
            for _ in range(500):
                if c.search.is_built() and not c.search.pending(1):
                    break
                await asyncio.sleep(0.01)
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    run(_drive())

    assert c.search.is_built() is True
    assert _count(c.search, "SELECT count(*) FROM search_chunks WHERE emb IS NULL") == 0


def _drive_until(service: Callable[[Any], Any], done: Callable[[], bool]) -> None:
    async def _drive() -> None:
        task = asyncio.create_task(service(None))
        try:
            for _ in range(500):
                if done():
                    break
                await asyncio.sleep(0.01)
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    run(_drive())


def test_the_warm_service_loads_both_rerankers_once_before_the_embedder_settles(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    c = _components(tmp_path)
    events: list[str] = []

    def documents(texts: list[str]) -> list[list[float]]:
        events.append("embed")
        return _fake_documents(texts)

    def load(model: str = rerank.DEFAULT) -> None:
        assert rerank.warming(model), "a find during the load must see it claimed"
        assert rerank.warming(), "and the main model stays claimed until it has loaded too"
        events.append(model)

    monkeypatch.setattr(embed, "embed_documents", documents)
    monkeypatch.setattr(rerank, "load", load)
    _drive_until(make_search_warm_service(c, settle=0.0, tick=0.01), lambda: rerank.DEFAULT in events and not c.search.pending(1))

    assert [e for e in events if e != "embed"] == ["mmarco-mminilm", rerank.DEFAULT]  # the cheap one first, each once
    assert events.index("mmarco-mminilm") < events.index("embed")  # the rerankers do not wait out the settle
    assert not rerank.warming()
    assert not rerank.warming("mmarco-mminilm")


def test_warm_up_scores_once_per_reranker_at_a_finds_shape(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[tuple[str, int]] = []

    def scored(query: str, passages: list[str], model: str = rerank.DEFAULT) -> list[float]:
        assert query
        calls.append((model, len(passages)))
        return [0.5] * len(passages)

    monkeypatch.setattr(rerank, "load", lambda _model=rerank.DEFAULT: None)
    monkeypatch.setattr(rerank, "score", scored)
    for model in ("mmarco-mminilm", rerank.DEFAULT):
        rerank.warm(model)
    assert calls == [("mmarco-mminilm", 30), (rerank.DEFAULT, 12)]
    assert rerank.status(["mmarco-mminilm", rerank.DEFAULT])["state"] == "ready"  # usable, not just opened


def test_the_warm_service_loads_the_embedder_even_when_nothing_is_pending(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    c = _components(tmp_path)
    queries: list[str] = []
    monkeypatch.setattr(c.search, "pending", lambda _limit: [])  # a vault whose chunks all carry vectors already
    monkeypatch.setattr(embed, "embed_query", lambda text: queries.append(text) or [0.0])
    _drive_until(make_search_warm_service(c, settle=0.0, tick=0.01), lambda: bool(queries))
    assert len(queries) == 1


def test_with_nothing_pending_the_embedder_loads_without_the_settle(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    c = _components(tmp_path)
    queries: list[str] = []
    monkeypatch.setattr(c.search, "pending", lambda _limit: [])
    monkeypatch.setattr(embed, "embed_query", lambda text: queries.append(text) or [0.0])
    monkeypatch.setattr(rerank, "load", lambda _model=rerank.DEFAULT: None)
    monkeypatch.setattr(rerank, "score", lambda _q, passages, model=rerank.DEFAULT: [0.5] * len(passages))
    ready = {"state": "ready", "embedder": "ready"}
    # The embedder's query comes before its status turns ready, so wait for the state the test asserts, not for the query.
    _drive_until(
        make_search_warm_service(c, settle=60.0, tick=0.01),
        lambda: all(search_warm.status(search_warm.rerank_models())[k] == v for k, v in ready.items()),
    )
    assert len(queries) == 1  # a minute's settle, and the embedder is up inside the test's few seconds
    status = search_warm.status(search_warm.rerank_models())
    assert {k: status[k] for k in ready} == ready


def test_the_embedder_loads_once_before_it_is_ready_even_when_every_vector_is_cached_and_a_find_loads_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from anyembed import LlamaCppEmbedder  # noqa: PLC0415 — this test alone builds one over a fake model

    gguf = tmp_path / "model.gguf"
    gguf.write_bytes(b"")
    settings = {k: v for k, v in embed._SETTINGS.items() if k not in {"repo_id", "filename"}}
    _FakeLlama.loads.clear()
    for name, tokens in (("_embedder", 512), ("_long_embedder", embed.LONG_MAX_TOKENS)):
        monkeypatch.setattr(
            embed, name, LlamaCppEmbedder(model_id=embed.MODEL_NAME, path=gguf, max_tokens=tokens, loader=_FakeLlama, **settings)
        )
    monkeypatch.delenv(
        embed.FAKE_MODELS_ENV
    )  # the suite fakes models by env; this test counts loads of the real embedder over a fake Llama
    monkeypatch.setattr(embed, "embed_documents", _REAL_EMBED_DOCUMENTS)
    monkeypatch.setattr(embed, "embed_query", _REAL_EMBED_QUERY)
    monkeypatch.setattr(rerank, "load", lambda _model=rerank.DEFAULT: None)
    monkeypatch.setattr(rerank, "score", lambda _q, passages, model=rerank.DEFAULT: [0.5] * len(passages))
    c = _components(tmp_path)
    models = search_warm.rerank_models()
    # A first start embeds everything, which fills the embedding cache ...
    _drive_until(
        make_search_warm_service(c, settle=0.0, tick=0.01),
        lambda: not c.search.pending(1) and search_warm.status(models)["state"] == "ready",
    )
    # ... then a restart that finds the same chunks pending takes every vector from it.
    _ = c.search._conn.execute("UPDATE search_chunks SET emb = NULL")
    for name in ("_embedder", "_long_embedder"):
        getattr(embed, name).close()
    _FakeLlama.loads.clear()
    loads_when_ready: list[int] = []
    polls: list[int] = []

    def ready() -> bool:
        polls.append(1)  # the first look comes before the service has started, with the first run's state
        if len(polls) > 1 and search_warm.status(models)["embedder"] == "ready":
            loads_when_ready.append(len(_FakeLlama.loads))
        return bool(loads_when_ready)

    _drive_until(make_search_warm_service(c, settle=0.0, tick=0.01), ready)

    assert loads_when_ready == [1]  # loaded through the throwaway query before health said ready
    assert embed.embed_query("what is the quorvex relay")
    assert len(_FakeLlama.loads) == 1  # the first find loads nothing


def test_a_bulk_embed_pass_still_waits_out_the_settle(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    c = _components(tmp_path)
    calls: list[int] = []
    monkeypatch.setattr(embed, "embed_documents", lambda texts: calls.append(len(texts)) or _fake_documents(texts))
    monkeypatch.setattr(rerank, "load", lambda _model=rerank.DEFAULT: None)
    monkeypatch.setattr(rerank, "score", lambda _q, passages, model=rerank.DEFAULT: [0.5] * len(passages))
    _create(c, "1", "Quorvex relay notes.")
    seen: list[str] = []

    def look() -> bool:
        seen.append(str(search_warm.status(search_warm.rerank_models())["state"]))
        return c.search.is_built() and rerank.status(search_warm.rerank_models())["state"] == "ready" and len(seen) > 20

    _drive_until(make_search_warm_service(c, settle=60.0, tick=0.01), look)
    assert calls == []  # chunks wait, the rerankers are up, the embedder has not started
    assert seen[-1] == "warming"  # and health does not call that warm


def test_both_rerankers_are_claimed_from_the_start_and_released_on_shutdown(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    c = _components(tmp_path)
    seen: list[tuple[bool, bool]] = []
    release = threading.Event()
    monkeypatch.setattr(rerank, "load", lambda _model=rerank.DEFAULT: release.wait(10))

    # A find that lands while the first model loads does not pay for either reranker.
    def look() -> bool:
        seen.append((rerank.warming(), rerank.warming("mmarco-mminilm")))
        if len(seen) > 5:
            release.set()  # let the held loads go before the drive cancels the service, which joins their threads
            return True
        return False

    try:
        _drive_until(make_search_warm_service(c, settle=60.0), look)
    finally:
        release.set()
    assert all(both == (True, True) for both in seen[1:])  # the first look is before the service has run
    assert not rerank.warming()
    assert not rerank.warming("mmarco-mminilm")


def test_a_reranker_load_that_blocks_its_thread_leaves_the_event_loop_turns(monkeypatch: pytest.MonkeyPatch) -> None:
    loading, release = threading.Event(), threading.Event()

    def blocked_warm(_model: str) -> None:
        loading.set()
        assert release.wait(5)

    monkeypatch.setattr(rerank, "warm", blocked_warm)

    async def ticks_while_loading() -> int:
        load = asyncio.create_task(search_warm.warm_reranker("mmarco-mminilm"))
        await asyncio.to_thread(loading.wait, 5)
        turns = 0
        while turns < 20:  # a loop the load blocks would never get here
            await asyncio.sleep(0.001)
            turns += 1
        release.set()
        await load
        return turns

    assert asyncio.run(ticks_while_loading()) == 20


@pytest.mark.usefixtures("fake_model")
def test_a_missing_reranker_does_not_stop_the_warm_service(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from a2kay.core.typed_errors import SearchAssetMissingError  # noqa: PLC0415

    c = _components(tmp_path)
    tried: list[str] = []

    def missing(model: str = rerank.DEFAULT) -> None:
        tried.append(model)
        msg = "no reranker"
        raise SearchAssetMissingError(msg, details={"asset": "rerank_model"})

    monkeypatch.setattr(rerank, "load", missing)
    _create(c, "1", "Quorvex relay notes.")
    service = make_search_warm_service(c, settle=0.0, tick=0.01)
    _drive_until(service, lambda: bool(tried) and c.search.is_built() and not c.search.pending(1))

    assert tried == ["mmarco-mminilm", rerank.DEFAULT]  # one failing does not stop the other from being tried
    assert not c.search.pending(1)
    assert not rerank.warming()  # handed back: the next find loads it, and fails loud there


@pytest.fixture
def blocked_build(monkeypatch: pytest.MonkeyPatch) -> Iterator[tuple[threading.Event, threading.Event]]:
    """``SearchStore.build`` that signals it started and waits to be released."""
    started, release = threading.Event(), threading.Event()
    original: Callable[..., Any] = SearchStore.build

    def build(self: SearchStore, *args: object, **kwargs: object) -> object:
        started.set()
        release.wait(timeout=30)
        return original(self, *args, **kwargs)

    monkeypatch.setattr(SearchStore, "build", build)
    yield started, release
    release.set()


def test_serve_is_ready_before_the_index_is(tmp_path: Path, blocked_build: tuple[threading.Event, threading.Event]) -> None:
    started, release = blocked_build
    c = _components(tmp_path)
    server = build_serve_server(c)

    async def _drive() -> bool:
        async with Client(server) as client:
            await asyncio.to_thread(started.wait, 30)
            await client.call_tool("find", {"limit": 1})
            built_while_serving = c.search.is_built()
            release.set()
            return built_while_serving

    assert run(_drive()) is False


# 9 ---------------------------------------------------------------------------


def test_another_verb_completes_while_a_cold_search_builds(tmp_path: Path, blocked_build: tuple[threading.Event, threading.Event]) -> None:
    started, release = blocked_build
    c = _components(tmp_path)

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


# The polite pass (ADR 0073) --------------------------------------------------


def test_the_background_pass_defaults_to_small_batches_and_half_the_cores(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(embed, "CGROUP_DIR", tmp_path)  # no quota: the gate may itself run in a limited container
    assert search_warm.BACKGROUND_BATCH == 2
    for cpus, threads in ((1, 1), (2, 1), (8, 4), (9, 4)):
        monkeypatch.setattr(embed, "host_cpus", lambda cpus=cpus: cpus)
        assert embed.embed_threads() == threads
    monkeypatch.setattr(embed, "host_cpus", lambda: 1)
    assert embed.embed_threads() == 1


def test_the_embedder_loads_with_its_threads_capped(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(embed, "CGROUP_DIR", tmp_path)
    seen: list[dict[str, Any]] = []
    fake = type("Llama", (), {"__init__": lambda _self, **kw: seen.append(kw)})
    monkeypatch.setattr("llama_cpp.Llama", fake)
    monkeypatch.setattr(embed, "host_cpus", lambda: 8)
    embed._llama(model_path="m", embedding=True)
    embed._llama(model_path="m", vocab_only=True)
    assert (seen[0]["n_threads"], seen[0]["n_threads_batch"]) == (4, 4)  # both: n_threads_batch would take every core
    assert "n_threads" not in seen[1]  # a vocabulary-only load computes nothing


def test_the_find_gate_waits_out_a_running_find_and_the_grace_after_it() -> None:
    now = [100.0]
    slept: list[float] = []

    async def sleep(seconds: float) -> None:
        slept.append(seconds)
        now[0] += seconds

    gate = FindGate(clock=lambda: now[0], sleep=sleep)

    async def _drive() -> None:
        await gate.quiet(2.0)  # never a find: no wait at all
        assert slept == []
        with gate.running():
            with gate.running():  # two finds at once
                assert gate.active == 2
            waiting = asyncio.create_task(gate.quiet(2.0))
            for _ in range(5):
                await asyncio.sleep(0)
            assert not waiting.done()  # one is still running
        await waiting
        assert slept == [2.0]  # the grace, counted from when the last one ended
        assert gate.active == 0

    run(_drive())


def _three_pending(tmp_path: Path) -> Components:
    c = _components(tmp_path)
    for i in range(3):
        _create(c, str(i + 1), f"quorvex body {i}")
    run(c.retrieval.ensure_search(c.write_scope.guard))
    assert c.search.pending(100)
    return c


@pytest.mark.usefixtures("fake_model")
def test_a_find_that_starts_mid_pass_holds_back_the_next_batch_until_it_ends(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    c = _three_pending(tmp_path)
    batches: list[int] = []
    in_flight, release, second = threading.Event(), threading.Event(), threading.Event()

    def documents(texts: list[str]) -> list[list[float]]:
        batches.append(len(texts))
        if len(batches) == 1:
            in_flight.set()
            assert release.wait(30)  # the first batch stays in flight until the find has started
        else:
            second.set()
        return _fake_documents(texts)

    monkeypatch.setattr(embed, "embed_documents", documents)
    waiting = len(c.search.pending(100))

    async def _drive() -> None:
        task = asyncio.create_task(make_search_warm_service(c, settle=0.0, tick=0.01, grace=0.0)(None))
        try:
            assert await asyncio.to_thread(in_flight.wait, 30)
            with c.retrieval.finds.running():  # a find starts while batch 1 is in flight
                release.set()  # the batch in flight finishes, and the pass comes back for the next one
                for _ in range(500):
                    if len(c.search.pending(100)) == waiting - 2:  # batch 1's two chunks are stored
                        break
                    await asyncio.sleep(0.01)
                # The negative side: a window in which the next batch would have started were nothing holding it back.
                assert not await asyncio.to_thread(second.wait, 0.5)
                assert batches == [2]
            assert await asyncio.to_thread(second.wait, 30)  # the find is over: the pass goes on
            for _ in range(500):
                if not c.search.pending(1):
                    break
                await asyncio.sleep(0.01)
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    run(_drive())
    assert not c.search.pending(1)
    assert max(batches) <= search_warm.BACKGROUND_BATCH  # the rest follow, small


@pytest.mark.usefixtures("fake_model")
def test_a_real_find_runs_inside_the_gate_and_says_semantic_partial_while_chunks_are_pending(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    c = _three_pending(tmp_path)
    run(search_warm.embed_batch(c.search, c.write_scope))  # one batch in: some chunks have vectors, some still wait
    during: list[int] = []

    def query(text: str) -> list[float]:
        during.append(c.retrieval.finds.active)  # the find's own query embedding runs inside the gate
        return _fake_vector(text)

    monkeypatch.setattr(embed, "embed_query", query)
    page = run(c.graph_router.query(text="quorvex"))
    assert page.semantic == "partial"
    assert during
    assert set(during) == {1}
    assert c.retrieval.finds.active == 0  # and the gate is open again when the find is over


class _BrokenCounts:
    """The failures a count can meet between batches: the store closed under it, or its table dropped by a rebuild."""

    def __init__(self, error: Exception) -> None:
        self.error = error

    def __call__(self, *_args: object) -> object:
        raise self.error


_COUNT_ERRORS = [sqlite3.ProgrammingError("Cannot operate on a closed database."), sqlite3.OperationalError("no such table: search_chunks")]


@pytest.mark.parametrize("error", _COUNT_ERRORS, ids=["closed", "dropped"])
def test_a_coverage_count_that_fails_does_not_end_the_warm_service_and_the_pass_goes_on(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, error: Exception
) -> None:
    c = _components(tmp_path)
    monkeypatch.setattr(embed, "embed_documents", _fake_documents)
    monkeypatch.setattr(rerank, "load", lambda _model=rerank.DEFAULT: None)
    c.search.build(c.layout.vault_root, c.ontology.schemas)
    monkeypatch.setattr(c.search, "coverage", _BrokenCounts(error))
    monkeypatch.setattr(c.search, "skipped_unembedded", _BrokenCounts(error))
    search_warm.reset_state()

    _drive_until(make_search_warm_service(c, settle=0.0, tick=0.01), lambda: not c.search.pending(1))

    assert not c.search.pending(1)  # every chunk embedded although no count ever succeeded
    shown = search_warm.status([])["coverage"]
    assert shown["percent"] == 0  # type: ignore[index] — never 100 before a count has been taken


def test_health_always_carries_coverage_in_one_shape_zeroed_until_the_first_count(tmp_path: Path) -> None:
    search_warm.reset_state()
    before = search_warm.status([])["coverage"]
    assert set(before) == set(search_warm.COVERAGE_KEYS)  # type: ignore[arg-type]
    assert (before["total"], before["percent"], before["pass"]) == (0, 0, "waiting")  # type: ignore[index]

    c = _components(tmp_path)
    c.search.build(c.layout.vault_root, c.ontology.schemas)
    run(search_warm._pass.refresh(c.search))
    after = search_warm.status([])["coverage"]
    assert set(after) == set(search_warm.COVERAGE_KEYS)  # type: ignore[arg-type]
    assert after["total"] > 0  # type: ignore[index,operator]
    assert after["percent"] == 0  # type: ignore[index]

    search_warm.reset_state()
    assert search_warm.status([])["coverage"] == before


def test_an_idle_pass_counts_at_most_once_a_minute_and_a_pass_with_work_counts_every_batch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    c = _components(tmp_path)
    c.search.build(c.layout.vault_root, c.ontology.schemas)
    counts: list[int] = []
    real = c.search.coverage

    def counted(skipped: int | None = None) -> Any:
        counts.append(1)
        return real(skipped)

    monkeypatch.setattr(c.search, "coverage", counted)
    search_warm.reset_state()

    run(search_warm._pass.refresh(c.search))
    run(search_warm._pass.refresh_if_due(c.search, done=0))  # idle, a moment later: no count
    assert len(counts) == 1
    run(search_warm._pass.refresh_if_due(c.search, done=2))  # a batch ran: counted
    assert len(counts) == 2


# 9 keep-warm: an idle server touches what a find reads (a2kay-6x01.56) ---------


class _Clock:
    """A clock the test moves by hand."""

    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


class _Touches:
    """Every call a keep-warm touch makes: the embedder, each reranker, the vector scan, the keyword read."""

    def __init__(self, c: Components, monkeypatch: pytest.MonkeyPatch) -> None:
        self.calls: list[object] = []

        def query(text: str) -> list[float]:
            self.calls.append("embed")
            return _fake_vector(text)

        def score(_question: str, passages: list[str], model: str = rerank.DEFAULT) -> list[float]:
            self.calls.append((model, len(passages)))
            return [0.5] * len(passages)

        real_vec, real_lex = c.search.vec, c.search.lex

        def vec(*args: Any, **kwargs: Any) -> Any:
            self.calls.append("vec")
            return real_vec(*args, **kwargs)

        def lex(*args: Any, **kwargs: Any) -> Any:
            self.calls.append("lex")
            return real_lex(*args, **kwargs)

        monkeypatch.setattr(embed, "warm_query", query)
        monkeypatch.setattr(rerank, "score", score)
        monkeypatch.setattr(c.search, "vec", vec)
        monkeypatch.setattr(c.search, "lex", lex)


def _idle_server(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, *, keep_warm: float
) -> tuple[Components, _Clock, _Touches, Callable[[Any], Any]]:
    c = _components(tmp_path)
    clock = _Clock()
    c.retrieval.finds = FindGate(clock=clock)
    touches = _Touches(c, monkeypatch)
    service = make_search_warm_service(c, settle=0.0, tick=0.01, clock=clock, keep_warm=keep_warm)
    return c, clock, touches, service


async def _ticks(n: int = 15) -> None:
    for _ in range(n):
        await asyncio.sleep(0.01)


async def _until(done: Callable[[], bool]) -> None:
    for _ in range(500):
        if done():
            return
        await asyncio.sleep(0.01)
    msg = "the condition never held"
    raise AssertionError(msg)


async def _until_warm(c: Components) -> None:
    await _until(lambda: search_warm.status([])["embedder"] == "ready" and not c.search.pending(1))


@pytest.mark.usefixtures("fake_model")
def test_an_idle_server_touches_its_models_and_index_once_the_cadence_has_passed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    c, clock, touches, service = _idle_server(tmp_path, monkeypatch, keep_warm=120.0)

    async def _drive() -> None:
        task = asyncio.create_task(service(None))
        try:
            await _until_warm(c)
            touches.calls.clear()
            clock.now += 119
            await _ticks()
            assert touches.calls == []  # not yet: the warm-up itself just did all of this
            clock.now += 2
            await _until(lambda: "lex" in touches.calls)
            await _ticks()
            assert touches.calls == ["embed", ("mmarco-mminilm", 1), (rerank.DEFAULT, 1), "vec", "lex"]
            clock.now += 10
            await _ticks()
            assert touches.calls.count("embed") == 1  # one touch per cadence, not one per tick
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    run(_drive())


@pytest.mark.usefixtures("fake_model")
def test_a_find_within_the_cadence_defers_the_touch_and_one_running_blocks_it(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    c, clock, touches, service = _idle_server(tmp_path, monkeypatch, keep_warm=120.0)

    async def _drive() -> None:
        task = asyncio.create_task(service(None))
        try:
            await _until_warm(c)
            touches.calls.clear()
            clock.now += 100
            with c.retrieval.finds.running():
                clock.now += 30  # a find is running at the cadence
                await _ticks()
            assert touches.calls == []
            clock.now += 50  # the find ended 50 s ago
            await _ticks()
            assert touches.calls == []
            clock.now += 80  # 130 s of quiet
            await _until(lambda: "lex" in touches.calls)
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    run(_drive())


@pytest.mark.usefixtures("fake_model")
def test_a_failed_touch_ends_nothing_and_is_tried_again_next_cadence(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    c, clock, touches, service = _idle_server(tmp_path, monkeypatch, keep_warm=60.0)

    def broken(_text: str) -> list[float]:
        touches.calls.append("embed")
        msg = "the model went away"
        raise RuntimeError(msg)

    monkeypatch.setattr(embed, "warm_query", broken)

    async def _drive() -> None:
        task = asyncio.create_task(service(None))
        try:
            await _until_warm(c)
            touches.calls.clear()
            for round_ in (1, 2):
                clock.now += 61
                await _until(lambda n=round_: touches.calls.count("embed") >= n)
            assert not task.done()
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    run(_drive())


async def _idle_for_a_cadence(c: Components, clock: _Clock, touches: _Touches, *, seconds: float = 130.0) -> None:
    await _until_warm(c)
    touches.calls.clear()  # the warm-up's own calls
    clock.now += seconds
    await _ticks()


def _drive_one(service: Callable[[Any], Any], scenario: Callable[[], Any]) -> None:
    async def _drive() -> None:
        task = asyncio.create_task(service(None))
        try:
            await scenario()
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    run(_drive())


def test_a_touch_waits_for_the_embedder_to_be_ready(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The autouse ``no_model`` makes the embedder fail, so the pass never calls it ready; the index reads as embedded."""
    c, clock, touches, service = _idle_server(tmp_path, monkeypatch, keep_warm=120.0)
    monkeypatch.setattr(c.search, "semantic", lambda: None)

    async def scenario() -> None:
        await _until(lambda: search_warm.status([])["embedder"] == "failed")
        touches.calls.clear()  # the warm-up's own calls
        clock.now += 500
        await _ticks()
        assert touches.calls == []

    _drive_one(service, scenario)


@pytest.mark.usefixtures("fake_model")
def test_a_touch_waits_for_a_chunk_to_be_embedded(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    c, clock, touches, service = _idle_server(tmp_path, monkeypatch, keep_warm=120.0)
    monkeypatch.setattr(c.search, "semantic", lambda: "off")

    async def scenario() -> None:
        await _idle_for_a_cadence(c, clock, touches)
        assert touches.calls == []

    _drive_one(service, scenario)


@pytest.mark.usefixtures("fake_model")
def test_a_reranker_whose_warm_up_failed_is_not_scored_by_a_touch(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    c, clock, touches, service = _idle_server(tmp_path, monkeypatch, keep_warm=120.0)

    async def scenario() -> None:
        await _until_warm(c)
        monkeypatch.setattr(rerank, "_failed", {rerank.DEFAULT})
        touches.calls.clear()
        clock.now += 130
        await _until(lambda: "lex" in touches.calls)
        assert ("mmarco-mminilm", 1) in touches.calls
        assert all(call != (rerank.DEFAULT, 1) for call in touches.calls)

    _drive_one(service, scenario)


@pytest.mark.usefixtures("fake_model")
def test_a_failing_touch_logs_once_per_streak_and_again_after_a_success(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    c, clock, touches, service = _idle_server(tmp_path, monkeypatch, keep_warm=60.0)
    working = embed.warm_query

    def broken(_text: str) -> list[float]:
        touches.calls.append("embed")
        msg = "the model went away"
        raise RuntimeError(msg)

    def failures() -> int:
        return sum("idle keep-warm failed" in m for m in caplog.messages)

    async def cadence(expect_embeds: int) -> None:
        clock.now += 61
        await _until(lambda: touches.calls.count("embed") >= expect_embeds)
        await _ticks()

    async def scenario() -> None:
        await _until_warm(c)
        touches.calls.clear()
        monkeypatch.setattr(embed, "warm_query", broken)
        await cadence(1)
        await cadence(2)
        assert failures() == 1  # two in a row: one line
        monkeypatch.setattr(embed, "warm_query", working)
        await cadence(3)  # a success ends the streak (the spy records the embed)
        monkeypatch.setattr(embed, "warm_query", broken)
        await cadence(4)
        assert failures() == 2

    with caplog.at_level(logging.INFO, logger="a2kay.startup"):
        _drive_one(service, scenario)


@pytest.mark.usefixtures("fake_model")
def test_a_touch_that_finds_the_index_closed_logs_one_short_line_and_no_traceback(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    c, clock, _touches, service = _idle_server(tmp_path, monkeypatch, keep_warm=60.0)

    def closed() -> None:
        msg = "Cannot operate on a closed database."
        raise sqlite3.ProgrammingError(msg)

    async def scenario() -> None:
        await _until_warm(c)
        monkeypatch.setattr(c.search, "semantic", closed)
        for _ in range(3):
            clock.now += 61
            await _ticks()

    with caplog.at_level(logging.INFO, logger="a2kay.startup"):
        _drive_one(service, scenario)
    lines = [r for r in caplog.records if "keep-warm" in r.getMessage()]
    assert [r.getMessage() for r in lines] == ["warm-up: the idle keep-warm stopped, the index is closed"]
    assert lines[0].exc_info is None


@pytest.mark.parametrize(
    ("environ", "expected"),
    [
        ({}, search_warm.KEEP_WARM_EVERY),
        ({"A2KAY_KEEP_WARM": ""}, search_warm.KEEP_WARM_EVERY),
        ({"A2KAY_KEEP_WARM": "on"}, search_warm.KEEP_WARM_EVERY),
        ({"A2KAY_KEEP_WARM": "TRUE"}, search_warm.KEEP_WARM_EVERY),
        ({"A2KAY_KEEP_WARM": "off"}, None),
        ({"A2KAY_KEEP_WARM": " OFF "}, None),
        ({"A2KAY_KEEP_WARM": "false "}, None),
        ({"A2KAY_KEEP_WARM": "no"}, None),
        ({"A2KAY_KEEP_WARM": "0"}, None),
        ({"A2KAY_KEEP_WARM": "0.0"}, None),
        ({"A2KAY_KEEP_WARM": "300"}, 300.0),
        ({"A2KAY_KEEP_WARM": "10"}, 10.0),
        ({"A2KAY_KEEP_WARM": "3"}, search_warm.KEEP_WARM_FLOOR),
        ({"A2KAY_KEEP_WARM": "0.5"}, search_warm.KEEP_WARM_FLOOR),
    ],
)
def test_the_keep_warm_cadence_reads_the_environment_and_off_stops_it(
    environ: dict[str, str], expected: float | None, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.WARNING, logger="a2kay.startup"):
        assert search_warm.keep_warm_every(environ) == expected
    assert caplog.messages == []


@pytest.mark.parametrize("value", ["disabled", "none", "-5", "nan", "inf", "1m"])
def test_an_unrecognised_keep_warm_value_warns_once_and_uses_the_default(value: str, caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.WARNING, logger="a2kay.startup"):
        assert search_warm.keep_warm_every({"A2KAY_KEEP_WARM": value}) == search_warm.KEEP_WARM_EVERY
    assert len(caplog.messages) == 1
    assert "A2KAY_KEEP_WARM" in caplog.messages[0]
    assert repr(value) in caplog.messages[0]


# cached vectors come back in bulk, not through the polite pass ----------------------------------------


_BULK = 3000
_SLICE = 500


def _bulk_index(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, *, cached: Callable[[int], bool]) -> tuple[Components, list[int]]:
    """An index of ``_BULK`` one-sentence chunks of one kind, newest last-numbered; the embed cache holds the vector of every
    chunk ``cached`` says. Returns the components and the numbers of the texts the model is asked to compute."""
    c = _components(tmp_path)
    c.search.build(c.layout.vault_root, c.ontology.schemas)
    rows = [
        (f"note/b{i}", "note", f"Notes/b{i}.md", 1, f"Fictional harbor remark number {i:05d}.", f"B{i}", float(i)) for i in range(_BULK)
    ]
    with c.search._write() as con:
        con.execute("DELETE FROM search_chunks")  # only the numbered chunks below
        con.executemany("INSERT INTO search_chunks(node_uri, type, file, line, body, title, recency) VALUES (?, ?, ?, ?, ?, ?, ?)", rows)
    everything = c.search.pending(_BULK + 10)
    kept = [p.text for p in everything if cached(int(p.body.split()[-1].rstrip(".")))]
    assert c.search.cache is not None
    c.search.cache.put(embed.MODEL_NAME, kept, _fake_documents(kept))
    computed: list[int] = []
    monkeypatch.setattr(
        embed, "embed_documents", lambda texts: computed.extend(int(t.split()[-1].rstrip(".")) for t in texts) or _fake_documents(texts)
    )
    monkeypatch.setattr(embed, "embed_query", _fake_vector)
    monkeypatch.setattr(rerank, "load", lambda _model=rerank.DEFAULT: None)
    monkeypatch.setattr(rerank, "score", lambda _q, passages, model=rerank.DEFAULT: [0.5] * len(passages))
    monkeypatch.setattr(search_warm, "RESTORE_SLICE", _SLICE)
    search_warm.reset_state()
    return c, computed


def test_a_rebuilt_index_with_a_whole_cache_is_restored_in_a_few_steps_with_no_model_call_and_the_loop_keeps_turning(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    c, computed = _bulk_index(tmp_path, monkeypatch, cached=lambda _i: True)
    turns = [0]
    seen_at: list[int] = []
    real = c.search.cached_vectors

    def watched(*args: Any, **kwargs: Any) -> Any:
        seen_at.append(turns[0])
        return real(*args, **kwargs)

    monkeypatch.setattr(c.search, "cached_vectors", watched)

    async def _drive() -> None:
        async def ticker() -> None:
            while True:
                turns[0] += 1
                await asyncio.sleep(0)

        beat = asyncio.create_task(ticker())
        task = asyncio.create_task(make_search_warm_service(c, settle=60.0, tick=0.01)(None))
        try:
            for _ in range(2000):
                if not c.search.pending(1):
                    break
                await asyncio.sleep(0.01)
        finally:
            for t in (task, beat):
                t.cancel()
            await asyncio.gather(task, beat, return_exceptions=True)

    run(_drive())

    assert computed == []  # the model computed nothing, and the 60 s settle that guards the polite pass was never waited
    assert c.search.semantic() is None
    assert 1 <= len(seen_at) <= _BULK // _SLICE + 2  # a handful of steps, not one per two chunks
    assert all(b > a for a, b in itertools.pairwise(seen_at))  # the loop turned between every two steps
    run(search_warm._pass.refresh(c.search))
    shown = search_warm.status([])["coverage"]
    assert (shown["percent"], shown["pending"]) == (100, 0)  # type: ignore[index]


def test_a_half_cached_index_restores_the_cached_half_first_and_embeds_the_rest_in_small_batches_newest_first(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    c, computed = _bulk_index(tmp_path, monkeypatch, cached=lambda i: i % 2 == 0)
    pending_at_first_compute: list[int] = []
    batches: list[int] = []
    model_documents = embed.embed_documents

    def documents(texts: list[str]) -> list[list[float]]:
        if not batches:
            pending_at_first_compute.append(len(c.search.pending(_BULK)))
        batches.append(len(texts))
        return model_documents(texts)

    monkeypatch.setattr(embed, "embed_documents", documents)

    _drive_until(make_search_warm_service(c, settle=0.0, tick=0.01, grace=0.0), lambda: not c.search.pending(1) and len(batches) > 0)

    assert pending_at_first_compute == [_BULK // 2]  # every cached chunk was back before the model computed its first text
    assert len(computed) == _BULK // 2
    assert all(i % 2 == 1 for i in computed)
    assert computed == sorted(computed, reverse=True)  # the newest of the rest first
    assert max(batches) <= search_warm.BACKGROUND_BATCH


def test_a_find_that_is_running_holds_back_the_cache_restore_until_it_ends(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    c, _computed = _bulk_index(tmp_path, monkeypatch, cached=lambda _i: True)
    steps = _counting(monkeypatch, SearchStore, "cached_vectors")

    async def _drive() -> None:
        task = asyncio.create_task(make_search_warm_service(c, settle=0.0, tick=0.01, grace=0.0)(None))
        try:
            with c.retrieval.finds.running():
                await asyncio.sleep(0.3)  # a window in which a step would have run were nothing holding it back
                assert steps == []
            for _ in range(2000):
                if not c.search.pending(1):
                    break
                await asyncio.sleep(0.01)
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    run(_drive())
    assert steps


def test_a_changed_chunk_text_is_not_given_the_cached_vector_of_its_old_text(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    c, _computed = _bulk_index(tmp_path, monkeypatch, cached=lambda _i: True)
    got = c.search.cached_vectors(10)
    rows = got.rows
    assert got.looked == len(rows) == 10
    with c.search._write() as con:  # the text changes between the read and the store
        con.execute("UPDATE search_chunks SET body = 'Edited fictional remark.' WHERE cid = ?", [rows[0][0]])

    c.search.fill(rows)

    assert c.search.pending(1)[0].cid == rows[0][0]  # still waiting for a vector of its new text
    assert len(c.search.pending(_BULK)) == _BULK - 9


def test_a_restore_whose_fill_keeps_refusing_still_ends_and_leaves_the_chunks_to_the_polite_pass(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    c, _computed = _bulk_index(tmp_path, monkeypatch, cached=lambda _i: True)
    steps = _counting(monkeypatch, SearchStore, "cached_vectors")
    real = c.search.fill
    monkeypatch.setattr(search_warm, "RESTORE_GIVE_UP", 10**6)  # the progress rule alone must end it, not the cold-cache exit
    monkeypatch.setattr(c.search, "fill", lambda rows: 0 if len(rows) > search_warm.BACKGROUND_BATCH else real(rows))

    run(asyncio.wait_for(search_warm.restore_cached(c, 0.0), 30))  # a restore that spins on the same rows never returns

    assert len(steps) <= _BULK // _SLICE + 1
    assert len(c.search.pending(_BULK + 1)) == _BULK  # nothing landed, nothing lost: all wait for the polite pass


def test_a_cold_cache_is_given_up_after_two_steps_and_the_polite_pass_then_embeds_everything(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    c, computed = _bulk_index(tmp_path, monkeypatch, cached=lambda _i: False)
    steps = _counting(monkeypatch, SearchStore, "cached_vectors")
    pendings = _counting(monkeypatch, SearchStore, "pending")

    run(search_warm.restore_cached(c, 0.0))

    assert len(steps) == search_warm.RESTORE_GIVE_UP  # not the whole index walked for nothing
    assert len(pendings) <= search_warm.RESTORE_GIVE_UP + 1
    assert len(c.search.pending(_BULK + 1)) == _BULK
    _drive_until(make_search_warm_service(c, settle=0.0, tick=0.01, grace=0.0), lambda: not c.search.pending(1))
    assert len(computed) == _BULK


def test_a_damaged_or_wrong_sized_cache_row_is_skipped_and_the_good_rows_around_it_are_restored(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from anyembed.cache import _hash  # noqa: PLC0415 — the cache's own key, to reach one row

    c, _computed = _bulk_index(tmp_path, monkeypatch, cached=lambda _i: True)
    assert c.search.cache is not None
    first, second = c.search.pending(2)
    _ = c.search.cache._conn.execute(
        "UPDATE embedding_cache SET vector = x'0102' WHERE model_id = ? AND text_hash = ?", [embed.MODEL_NAME, _hash(first.text)]
    )
    c.search.cache.put(embed.MODEL_NAME, [second.text], [[0.5, 0.5, 0.5]])  # a vector of another dimension

    run(search_warm.restore_cached(c, 0.0))

    assert {p.cid for p in c.search.pending(_BULK)} == {first.cid, second.cid}  # only the two bad ones wait
