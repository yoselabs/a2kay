"""The pinned model cache (services/search/model_cache.py): what counts as present, what a pull
verifies, and which commit ``main`` names afterwards. The pull as an operator sees it, at serve
start and as ``a2kay models pull``, is in ``tests/usecases/owner/check_vault_health.feature``;
the real download from the Hub is the ``models`` eval (``src/evals/models/``, ``just eval models``).
"""

from __future__ import annotations

import hashlib
import os
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import TYPE_CHECKING, override

import pytest

from a2kay.core.typed_errors import SearchAssetMissingError
from a2kay.services.search import hub_cache, model_cache
from a2kay.services.search.model_cache import ModelCache, ModelFile, repo_dir, snapshot_path

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path

    from a2kay.services.search.model_cache import FileProgress

_CONTENT = b"weights\n" * 32
_REV = "a" * 40
_FILE = ModelFile("acme/zephyr-small", _REV, "model.bin", len(_CONTENT), hashlib.sha256(_CONTENT).hexdigest())


def _writes(content: bytes) -> model_cache.Fetch:
    def fetch(file: ModelFile, cache: Path, progress: FileProgress) -> Path:
        path = snapshot_path(cache, file)
        path.parent.mkdir(parents=True, exist_ok=True)
        _ = path.write_bytes(content)
        progress(len(content))
        return path

    return fetch


@pytest.mark.parametrize(
    ("held", "missing"),
    [
        (None, True),
        (_CONTENT, False),
        (_CONTENT[:-1], True),  # cut short: a size other than the pin's
    ],
    ids=["absent", "present", "short"],
)
def test_a_file_is_missing_unless_its_pinned_snapshot_has_the_pinned_size(tmp_path: Path, held: bytes | None, missing: bool) -> None:
    if held is not None:
        path = snapshot_path(tmp_path, _FILE)
        path.parent.mkdir(parents=True)
        _ = path.write_bytes(held)
    assert ModelCache(tmp_path, [_FILE], _writes(_CONTENT)).missing() == ([_FILE] if missing else [])


@pytest.mark.parametrize(
    ("served", "verified"),
    [
        (_CONTENT, True),
        (_CONTENT.upper(), False),  # the pinned size, other bytes
        (_CONTENT + b"x", False),
    ],
    ids=["pinned bytes", "other bytes", "other size"],
)
def test_a_pulled_file_counts_only_when_its_bytes_hash_to_the_pin(tmp_path: Path, served: bytes, verified: bool) -> None:
    cache = ModelCache(tmp_path, [_FILE], _writes(served))
    seen: list[tuple[int, int]] = []
    if verified:
        cache.pull(progress=lambda done, total: seen.append((done, total)))
        assert cache.missing() == []
        assert seen[-1] == (_FILE.size, _FILE.size)
    else:
        with pytest.raises(SearchAssetMissingError, match="does not match its pin"):
            cache.pull()
        # Removed, so the next pull fetches it again rather than trusting it.
        assert not snapshot_path(tmp_path, _FILE).exists()


def test_a_failed_fetch_names_the_file_and_the_reason(tmp_path: Path) -> None:
    def refuse(_file: ModelFile, _cache: Path, _progress: FileProgress) -> Path:
        reason = "connection reset by peer"
        raise OSError(reason)

    with pytest.raises(
        SearchAssetMissingError, match=r"pulling acme/zephyr-small/model\.bin@aaaaaaaaaaaa failed: connection reset by peer"
    ):
        ModelCache(tmp_path, [_FILE], refuse).pull()


@pytest.mark.parametrize("before", [None, "b" * 40, _REV], ids=["no main", "main elsewhere", "main at the pin"])
def test_after_a_pull_main_names_the_pinned_commit(tmp_path: Path, before: str | None) -> None:
    ref = repo_dir(tmp_path, _FILE.repo) / "refs" / "main"
    if before is not None:
        ref.parent.mkdir(parents=True)
        _ = ref.write_text(before, encoding="utf-8")
    ModelCache(tmp_path, [_FILE], _writes(_CONTENT)).pull()
    assert ref.read_text(encoding="utf-8") == _REV


@pytest.mark.parametrize(
    ("env", "expected"),
    [
        ({"HF_HUB_CACHE": "/hub", "HF_HOME": "/home"}, "/hub"),
        ({"HF_HOME": "/home"}, "/home/hub"),
    ],
    ids=["hub cache wins", "under HF_HOME"],
)
def test_the_cache_is_the_one_the_loaders_read(monkeypatch: pytest.MonkeyPatch, env: dict[str, str], expected: str) -> None:
    monkeypatch.delenv("HF_HUB_CACHE", raising=False)
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    assert str(hub_cache.hub_cache_dir()) == expected


class _Hub:
    """A Hub stand-in over HTTP: serves ``_CONTENT`` at the resolve path, honours ``Range``, can cut a body short."""

    def __init__(self, *, honour_range: bool = True) -> None:
        self.requests: list[str | None] = []
        self.cut_first_body_at: int | None = None
        hub = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                header = self.headers.get("Range")
                hub.requests.append(header)
                start = int(header.removeprefix("bytes=").split("-")[0]) if header and honour_range else 0
                body = _CONTENT[start:]
                self.send_response(206 if start else 200)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                cut, hub.cut_first_body_at = hub.cut_first_body_at, None
                _ = self.wfile.write(body if cut is None else body[:cut])
                self.wfile.flush()
                if cut is not None:
                    self.close_connection = True

            @override
            def log_message(self, format: str, *args: object) -> None:
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)

    def __enter__(self) -> _Hub:
        self.thread.start()
        return self

    def __exit__(self, *_exc: object) -> None:
        self.server.shutdown()
        self.server.server_close()


@pytest.fixture
def hub(monkeypatch: pytest.MonkeyPatch) -> Iterator[_Hub]:
    monkeypatch.setattr(model_cache, "_RETRY_DELAY", 0.0)
    with _Hub() as served:
        monkeypatch.setenv("HF_ENDPOINT", f"http://127.0.0.1:{served.server.server_port}")
        yield served


def _blobs(cache: Path) -> Path:
    return repo_dir(cache, _FILE.repo) / "blobs"


def test_a_pull_continues_a_partial_file_a_killed_pull_left(tmp_path: Path, hub: _Hub) -> None:
    _blobs(tmp_path).mkdir(parents=True)
    _ = (_blobs(tmp_path) / f"{_FILE.sha256}.partial").write_bytes(_CONTENT[:100])
    seen: list[int] = []
    ModelCache(tmp_path, [_FILE], model_cache.fetch_from_hub).pull(progress=lambda done, _total: seen.append(done))
    assert hub.requests == ["bytes=100-"]
    assert seen[0] == 100
    assert snapshot_path(tmp_path, _FILE).read_bytes() == _CONTENT
    assert not (_blobs(tmp_path) / f"{_FILE.sha256}.partial").exists()


def test_a_connection_cut_mid_body_resumes_from_what_arrived(tmp_path: Path, hub: _Hub) -> None:
    hub.cut_first_body_at = 60
    ModelCache(tmp_path, [_FILE], model_cache.fetch_from_hub).pull()
    assert hub.requests == [None, "bytes=60-"]
    assert snapshot_path(tmp_path, _FILE).read_bytes() == _CONTENT


def test_a_server_that_ignores_range_restarts_the_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    with _Hub(honour_range=False) as served:
        monkeypatch.setenv("HF_ENDPOINT", f"http://127.0.0.1:{served.server.server_port}")
        _blobs(tmp_path).mkdir(parents=True)
        _ = (_blobs(tmp_path) / f"{_FILE.sha256}.partial").write_bytes(b"junk" * 10)
        ModelCache(tmp_path, [_FILE], model_cache.fetch_from_hub).pull()
    assert snapshot_path(tmp_path, _FILE).read_bytes() == _CONTENT


def test_a_partial_that_fails_its_pin_is_not_kept(tmp_path: Path, hub: _Hub) -> None:
    _blobs(tmp_path).mkdir(parents=True)
    partial = _blobs(tmp_path) / f"{_FILE.sha256}.partial"
    _ = partial.write_bytes(b"X" * 100)  # not the pinned bytes: the resumed file hashes wrong
    with pytest.raises(SearchAssetMissingError, match="does not match its pin"):
        ModelCache(tmp_path, [_FILE], model_cache.fetch_from_hub).pull()
    assert not partial.exists()
    assert not snapshot_path(tmp_path, _FILE).exists()
    ModelCache(tmp_path, [_FILE], model_cache.fetch_from_hub).pull()  # the next pull starts clean and verifies
    assert hub.requests[-1] is None
    assert ModelCache(tmp_path, [_FILE], model_cache.fetch_from_hub).missing() == []


def test_leftovers_of_huggingface_hub_go_once_stale(tmp_path: Path, hub: _Hub) -> None:
    _ = hub
    _blobs(tmp_path).mkdir(parents=True)
    old, fresh = _blobs(tmp_path) / "e1.cafe.incomplete", _blobs(tmp_path) / "e2.beef.incomplete"
    _ = old.write_bytes(b"x")
    _ = fresh.write_bytes(b"x")
    long_ago = time.time() - 2 * model_cache._STALE_SECONDS
    os.utime(old, (long_ago, long_ago))
    ModelCache(tmp_path, [_FILE], model_cache.fetch_from_hub).pull()
    assert not old.exists()
    assert fresh.exists()  # maybe a live download's


def test_both_first_stage_graphs_are_pinned_and_this_machine_pulls_only_its_own() -> None:
    """The arm64 and x86 builds are each pinned (repository, commit, size, sha256); ``PINNED`` holds the one for this CPU."""
    from a2kay.services.search import rerank  # noqa: PLC0415

    assert set(model_cache.FIRST_GRAPHS) == set(rerank.ARCHS)
    for family, file in model_cache.FIRST_GRAPHS.items():
        assert file.name == f"onnx/model_qint8_{family}.onnx"
        assert (file.revision, file.size) == (model_cache.FIRST_REVISION, 118620017)
        assert len(file.sha256) == 64
    ours = model_cache.FIRST_GRAPHS[rerank.arch()]
    held = [f for f in model_cache.PINNED if f.name.startswith("onnx/model_qint8_")]
    assert held == [ours]
    assert {f.repo for f in model_cache.PINNED} == {
        "ggml-org/embeddinggemma-300M-GGUF",
        "onnx-community/bge-reranker-v2-m3-ONNX",
        "cross-encoder/mmarco-mMiniLMv2-L12-H384-v1",
    }
