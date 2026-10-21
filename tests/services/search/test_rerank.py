"""a2kay's reranker on onnxruntime (services/search/rerank.py), without its weights.

What the model ranks needs the real weights: that check is the `models` eval (`evals/models/`,
`just eval models`). The suite's `rerank.score` and `rerank.load` are fakes (`tests/conftest.py`);
these drive `LocalReranker` itself.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import TYPE_CHECKING

import pytest

from a2kay.core.typed_errors import SearchAssetMissingError
from a2kay.services.search import rerank

if TYPE_CHECKING:
    from collections.abc import Callable


def test_a_missing_model_surfaces_as_a_missing_asset(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The real load, offline over an empty Hugging Face cache: no download, a loud refusal."""
    monkeypatch.setenv("HF_HOME", str(tmp_path))
    monkeypatch.delenv("HF_HUB_CACHE", raising=False)
    with pytest.raises(SearchAssetMissingError) as err:
        rerank.LocalReranker(rerank.MODELS[rerank.DEFAULT]).load()
    assert err.value.details == {"asset": "rerank_model"}


def test_the_default_reranker_is_the_fp32_onnx_export_of_bge_reranker_v2_m3() -> None:
    model = rerank.MODELS[rerank.DEFAULT]
    assert (model.repo, model.graph, model.weights) == ("onnx-community/bge-reranker-v2-m3-ONNX", "onnx/model.onnx", "onnx/model.onnx_data")


def test_nothing_is_scored_without_loading_when_there_are_no_passages() -> None:
    assert rerank.LocalReranker(rerank.MODELS[rerank.DEFAULT]).score("anything", []) == []


def _shared_blob_snapshot(cache: Path, graph: bytes, weights: bytes, tag: str) -> tuple[Path, Path]:
    """A snapshot as huggingface_hub 1.33 lays one out with its shared blob store: the snapshot's
    files are symlinks to the repo's blobs, which are symlinks into ``blobs/<2-hex>/``, a folder
    per file. onnxruntime >= 1.31 refuses weights outside the graph's real folder."""
    repo = cache / "models--acme--reranker"
    snap = repo / "snapshots" / tag / "onnx"
    snap.mkdir(parents=True)
    (repo / "blobs").mkdir(exist_ok=True)
    out: list[Path] = []
    for name, data, store in (("model.onnx", graph, f"3d{tag}"), ("model.onnx_data", weights, f"87{tag}")):
        stored = cache / "blobs" / store[:2] / f"{store}{name}"
        stored.parent.mkdir(parents=True, exist_ok=True)
        _ = stored.write_bytes(data)
        blob = repo / "blobs" / f"etag-{tag}-{name}"
        blob.symlink_to(stored)
        (snap / name).symlink_to(blob)
        out.append(snap / name)
    return out[0], out[1]


def test_the_graph_is_opened_from_a_folder_that_holds_its_weights_under_their_own_name(tmp_path: Path) -> None:
    """a2kay-aqku: on the owner's Mac the graph and its weights resolved into two blob folders."""
    graph, weights = _shared_blob_snapshot(tmp_path / "hub", b"graph", b"weights", "r1")
    opened = rerank.beside(graph, weights, tmp_path / "a2kay-onnx")
    real = Path(os.path.realpath(opened))
    assert real.parent == Path(os.path.realpath(real.parent / "model.onnx_data")).parent
    assert (real.read_bytes(), (real.parent / "model.onnx_data").read_bytes()) == (b"graph", b"weights")
    # Linked, not copied: the 2.3 GB of weights take no second copy on disk.
    assert (real.parent / "model.onnx_data").samefile(weights)


@pytest.mark.parametrize("link", [os.link, None], ids=["linked", "copied"])
def test_opening_again_reuses_the_folder_and_a_new_revision_replaces_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, link: Callable[..., None] | None
) -> None:
    if link is None:  # another volume: a hard link is refused, and the files are copied

        def refuse(*_args: object, **_kwargs: object) -> None:
            raise OSError(18, "Invalid cross-device link")

        monkeypatch.setattr(os, "link", refuse)
    root = tmp_path / "a2kay-onnx"
    graph, weights = _shared_blob_snapshot(tmp_path / "hub", b"graph", b"weights", "r1")
    first = rerank.beside(graph, weights, root)
    stamp = (first.parent / "model.onnx_data").stat().st_mtime_ns
    assert rerank.beside(graph, weights, root) == first
    assert (first.parent / "model.onnx_data").stat().st_mtime_ns == stamp
    graph2, weights2 = _shared_blob_snapshot(tmp_path / "hub", b"graph v2", b"weights v2", "r2")
    second = rerank.beside(graph2, weights2, root)
    assert second.read_bytes() == b"graph v2"
    assert [p.name for p in root.iterdir()] == [second.parent.name]
