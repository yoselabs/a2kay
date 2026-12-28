from __future__ import annotations

import threading
import time

import pytest

from a2kay.core.typed_errors import SearchAssetMissingError
from a2kay.services.search import embed


def test_a_missing_model_surfaces_as_a_missing_asset(monkeypatch: pytest.MonkeyPatch) -> None:
    from anyembed import LlamaCppEmbedder  # noqa: PLC0415

    monkeypatch.delenv(embed.FAKE_MODELS_ENV)
    absent = LlamaCppEmbedder(model_id=embed.MODEL_NAME, dim=embed.EMBED_DIM, repo_id="definitely-not/a-real-repo-xyz", filename="m.gguf")
    monkeypatch.setattr(embed, "_embedder", absent)
    with pytest.raises(SearchAssetMissingError) as err:
        embed.embed_query("x")
    assert err.value.details == {"asset": "embedding_model"}


class _OneAtATime:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.in_batch = threading.Event()
        self.release = threading.Event()

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        with self._lock:
            self.in_batch.set()
            assert self.release.wait(timeout=5), "the batch was never released"
        return [[0.0] * embed.EMBED_DIM for _ in texts]

    def embed_query(self, text: str) -> list[float]:
        with self._lock:
            return [0.0] * embed.EMBED_DIM


def test_a_query_that_arrives_during_a_batch_reports_its_wait_and_one_that_arrives_idle_reports_none(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake = _OneAtATime()
    monkeypatch.setattr(embed, "_hash", fake)
    monkeypatch.setattr(embed, "activity", embed._Activity())
    assert not embed.activity.batch_in_flight

    embed.embed_query("idle")
    idle = embed.activity.last_query
    assert idle is not None
    assert (idle.wait_ms, idle.behind_batch) == (0, False)

    batch = threading.Thread(target=embed.embed_documents, args=(["a", "b"],))
    batch.start()
    assert fake.in_batch.wait(5)
    assert embed.activity.batch_in_flight
    query = threading.Thread(target=embed.embed_query, args=("find",))
    query.start()
    time.sleep(0.15)
    fake.release.set()
    batch.join(5)
    query.join(5)

    timing = embed.activity.last_query
    assert timing is not None
    assert timing.behind_batch
    assert timing.wait_ms >= 100
    assert not embed.activity.batch_in_flight


def test_the_embedder_threads_are_half_of_the_cpus_the_container_may_use(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(embed, "available_cpus", lambda: 4)
    assert embed.embed_threads() == 2


def test_a_long_batch_is_in_flight_but_a_query_is_not_behind_it_as_the_long_embedder_has_its_own_lock() -> None:
    act = embed._Activity()
    with act.batch("long"):
        assert act.batch_in_flight
        _, timing = act.query(lambda: [0.0])
    assert (timing.behind_batch, timing.wait_ms) == (False, 0)
    assert not act.batch_in_flight
