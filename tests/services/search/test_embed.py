"""a2kay's embedding model on the shelf's GGUF backend (services/search/embed.py), without its weights.

What the model embeds (the prompts, the 768-d unit vectors, the long embedder, a clean exit)
needs the real weights: those checks are the `models` eval (`evals/models/`, `just eval models`).
"""

from __future__ import annotations

import threading
import time
from typing import TYPE_CHECKING

import pytest

from a2kay.core.typed_errors import SearchAssetMissingError
from a2kay.services.search import embed

if TYPE_CHECKING:
    from pathlib import Path


def test_a_missing_model_surfaces_as_a_missing_asset(monkeypatch: pytest.MonkeyPatch) -> None:
    """The real embed path, not the suite's fake: it loads nothing, the repo is absent (offline, no download)."""
    from anyembed import LlamaCppEmbedder  # noqa: PLC0415

    monkeypatch.delenv(embed.FAKE_MODELS_ENV)
    absent = LlamaCppEmbedder(model_id=embed.MODEL_NAME, dim=embed.EMBED_DIM, repo_id="definitely-not/a-real-repo-xyz", filename="m.gguf")
    monkeypatch.setattr(embed, "_embedder", absent)
    with pytest.raises(SearchAssetMissingError) as err:
        embed.embed_query("x")
    assert err.value.details == {"asset": "embedding_model"}


class _OneAtATime:
    """The fake embedder with the real one's lock (``LlamaCppEmbedder`` runs one call at a time); a batch blocks until released."""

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
    time.sleep(0.15)  # the query is parked behind the batch
    fake.release.set()
    batch.join(5)
    query.join(5)

    timing = embed.activity.last_query
    assert timing is not None
    assert timing.behind_batch
    assert timing.wait_ms >= 100
    assert not embed.activity.batch_in_flight


@pytest.mark.parametrize(
    ("files", "host_cpus", "expected"),
    [
        pytest.param({}, 8, 8, id="no-cgroup-files"),
        pytest.param({"cpu.max": "max 100000\n"}, 8, 8, id="v2-unlimited"),
        pytest.param({"cpu.max": "200000 100000\n"}, 16, 2, id="v2-two-cpus"),
        pytest.param({"cpu.max": "150000 100000\n"}, 16, 2, id="v2-one-and-a-half-rounds-up"),
        pytest.param({"cpu.max": "50000 100000\n"}, 16, 1, id="v2-half-a-cpu-is-one"),
        pytest.param({"cpu.max": "800000 100000\n"}, 4, 4, id="v2-quota-above-the-host"),
        pytest.param({"cpu/cpu.cfs_quota_us": "300000\n", "cpu/cpu.cfs_period_us": "100000\n"}, 16, 3, id="v1-three-cpus"),
        pytest.param({"cpu,cpuacct/cpu.cfs_quota_us": "200000\n", "cpu,cpuacct/cpu.cfs_period_us": "100000\n"}, 16, 2, id="v1-cpu-cpuacct"),
        pytest.param({"cpu/cpu.cfs_quota_us": "-1\n", "cpu/cpu.cfs_period_us": "100000\n"}, 8, 8, id="v1-unlimited"),
        pytest.param({"cpu.max": "garbage"}, 8, 8, id="unreadable-quota-is-no-quota"),
    ],
)
def test_the_cpus_a_container_may_use_are_its_cgroup_quota_not_the_hosts_cores(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, files: dict[str, str], host_cpus: int, expected: int
) -> None:
    """`os.cpu_count()` is the host's: under `cpus: 2` on 16 cores the embedder would start 8 spinning threads."""
    for name, text in files.items():
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        _ = (tmp_path / name).write_text(text, encoding="utf-8")
    monkeypatch.setattr(embed, "host_cpus", lambda: host_cpus)
    assert embed.available_cpus(tmp_path) == expected


def test_the_host_cpus_are_the_affinity_when_there_is_one_else_the_core_count(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("os.sched_getaffinity", lambda _pid: {0, 1, 2}, raising=False)
    assert embed.host_cpus() == 3
    monkeypatch.delattr("os.sched_getaffinity")
    monkeypatch.setattr("os.cpu_count", lambda: 6)
    assert embed.host_cpus() == 6
    monkeypatch.setattr("os.cpu_count", lambda: None)
    assert embed.host_cpus() == 1


def test_the_embedder_threads_are_half_of_the_cpus_the_container_may_use(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _ = (tmp_path / "cpu.max").write_text("400000 100000\n", encoding="utf-8")
    monkeypatch.setattr(embed, "host_cpus", lambda: 32)
    monkeypatch.setattr(embed, "CGROUP_DIR", tmp_path)
    assert embed.embed_threads() == 2


def test_a_long_batch_is_in_flight_but_a_query_is_not_behind_it_as_the_long_embedder_has_its_own_lock() -> None:
    act = embed._Activity()
    with act.batch("long"):
        assert act.batch_in_flight
        _, timing = act.query(lambda: [0.0])
    assert (timing.behind_batch, timing.wait_ms) == (False, 0)
    assert not act.batch_in_flight
