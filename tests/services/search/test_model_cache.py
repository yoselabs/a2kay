"""The pinned model cache (services/search/model_cache.py): what counts as present, what a pull
verifies, and which commit ``main`` names afterwards. The pull as an operator sees it, at serve
start and as ``a2kay models pull``, is in ``tests/usecases/owner/check_vault_health.feature``;
the real download from the Hub runs only in the ``model`` layer, below.
"""

from __future__ import annotations

import hashlib
import os
import subprocess
import sys
from typing import TYPE_CHECKING

import pytest

from a2kay.core.typed_errors import SearchAssetMissingError
from a2kay.services.search import embed, model_cache
from a2kay.services.search.model_cache import ModelCache, ModelFile, repo_dir, snapshot_path

if TYPE_CHECKING:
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
    assert str(model_cache.hub_cache_dir()) == expected


@pytest.mark.model
def test_a_real_pull_leaves_both_models_loadable_offline_at_their_pins() -> None:
    """Pulls into the Hugging Face cache the model layer reads (nothing, where the pins are
    there), then loads both models in a child with the Hub off, as search loads them."""
    cache = ModelCache.from_env()
    cache.pull()
    assert cache.missing() == []
    probe = (
        "from a2kay.services.search import embed, rerank\n"
        "rerank.LocalReranker(rerank.MODELS[rerank.DEFAULT]).load()\n"
        "print(embed._embedder.resolve())\n"
    )
    env = {**os.environ, "HF_HUB_OFFLINE": "1"}
    env.pop(embed.FAKE_MODELS_ENV, None)
    run = subprocess.run([sys.executable, "-c", probe], capture_output=True, text=True, env=env, check=False, timeout=300)
    assert run.returncode == 0, run.stderr
    assert f"snapshots/{model_cache.EMBED_REVISION}/" in run.stdout
