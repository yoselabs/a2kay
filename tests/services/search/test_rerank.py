"""a2kay's reranker on onnxruntime (services/search/rerank.py), without its weights.

What the model ranks needs the real weights: that check is the `models` eval (`evals/models/`,
`just eval models`). The suite's `rerank.score` and `rerank.load` are fakes (`tests/conftest.py`);
these drive `LocalReranker` itself.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from a2kay.core.typed_errors import SearchAssetMissingError
from a2kay.services.search import rerank

if TYPE_CHECKING:
    from pathlib import Path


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
