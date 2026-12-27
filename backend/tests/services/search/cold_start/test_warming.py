from __future__ import annotations

import asyncio
import threading
from typing import TYPE_CHECKING, ClassVar

import pytest

from a2kay.services.search import embed, rerank
from a2kay.services.search import warm as search_warm
from a2kay.services.search.warm import make_search_warm_service
from tests.services.search._warm_support import components, fake_documents

if TYPE_CHECKING:
    from pathlib import Path

from tests.services.search.cold_start._helpers import _create, _drive_until

_REAL_EMBED_DOCUMENTS, _REAL_EMBED_QUERY = embed.embed_documents, embed.embed_query


class _FakeLlama:
    """What ``llama_cpp.Llama`` is to the embedder: loads are counted, a vocab-only load apart (no weights)."""

    loads: ClassVar[list[int]] = []

    def __init__(self, **kwargs: object) -> None:
        if not kwargs.get("vocab_only"):
            self.loads.append(1)

    def tokenize(self, text: bytes, add_bos: bool = True) -> list[int]:  # noqa: FBT002 — llama_cpp's signature
        return list(range(min(len(text), 8)))

    def detokenize(self, tokens: list[int], /) -> bytes:  # the `LlamaModel` protocol; a text of 8 tokens is never cut
        return bytes(tokens)

    def embed(self, texts: list[str], normalize: bool = True) -> list[list[float]]:  # noqa: FBT002
        return [[0.1] * embed.EMBED_DIM for _ in texts]


def test_the_warm_service_loads_both_rerankers_once_before_the_embedder_settles(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    c = components(tmp_path)
    events: list[str] = []

    def documents(texts: list[str]) -> list[list[float]]:
        events.append("embed")
        return fake_documents(texts)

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
    c = components(tmp_path)
    queries: list[str] = []
    monkeypatch.setattr(c.search, "pending", lambda _limit: [])  # a vault whose chunks all carry vectors already
    monkeypatch.setattr(embed, "embed_query", lambda text: queries.append(text) or [0.0])
    _drive_until(make_search_warm_service(c, settle=0.0, tick=0.01), lambda: bool(queries))
    assert len(queries) == 1


def test_with_nothing_pending_the_embedder_loads_without_the_settle(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    c = components(tmp_path)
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
    _FakeLlama.loads.clear()
    for name, tokens in (("_embedder", 512), ("_long_embedder", embed.LONG_MAX_TOKENS)):
        embedder = LlamaCppEmbedder(
            model_id=embed.MODEL_NAME,
            path=gguf,
            max_tokens=tokens,
            loader=_FakeLlama,
            dim=embed._SETTINGS["dim"],
            pooling=embed._SETTINGS["pooling"],
            query_prefix=embed._SETTINGS["query_prefix"],
            document_prefix=embed._SETTINGS["document_prefix"],
        )
        monkeypatch.setattr(embed, name, embedder)
    monkeypatch.delenv(
        embed.FAKE_MODELS_ENV
    )  # the suite fakes models by env; this test counts loads of the real embedder over a fake Llama
    monkeypatch.setattr(embed, "embed_documents", _REAL_EMBED_DOCUMENTS)
    monkeypatch.setattr(embed, "embed_query", _REAL_EMBED_QUERY)
    monkeypatch.setattr(rerank, "load", lambda _model=rerank.DEFAULT: None)
    monkeypatch.setattr(rerank, "score", lambda _q, passages, model=rerank.DEFAULT: [0.5] * len(passages))
    c = components(tmp_path)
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
    c = components(tmp_path)
    calls: list[int] = []
    monkeypatch.setattr(embed, "embed_documents", lambda texts: calls.append(len(texts)) or fake_documents(texts))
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
    c = components(tmp_path)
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

    c = components(tmp_path)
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
