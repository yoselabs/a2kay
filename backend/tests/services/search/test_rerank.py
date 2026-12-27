"""a2kay's reranker on onnxruntime (services/search/rerank.py), without its weights.

What the model ranks needs the real weights: that check is the `models` eval (`src/evals/models/`,
`just eval models`). The suite's `rerank.score` and `rerank.load` are fakes (`tests/conftest.py`);
these drive `LocalReranker` itself.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, cast

import pytest

from a2kay.core.typed_errors import SearchAssetMissingError
from a2kay.services.search import rerank

if TYPE_CHECKING:
    from pathlib import Path

    import numpy as np
    from numpy.typing import NDArray
    from onnxruntime import InferenceSession
    from tokenizers import Tokenizer


def test_a_missing_model_surfaces_as_a_missing_asset(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The real load, offline over an empty Hugging Face cache: no download, a loud refusal."""
    monkeypatch.setenv("HF_HOME", str(tmp_path))
    monkeypatch.delenv("HF_HUB_CACHE", raising=False)
    with pytest.raises(SearchAssetMissingError) as err:
        rerank.LocalReranker(rerank.MODELS[rerank.DEFAULT]).load()
    assert err.value.details == {"asset": "rerank_model"}


def test_the_default_reranker_is_the_int8_onnx_export_of_bge_reranker_v2_m3() -> None:
    model = rerank.MODELS[rerank.DEFAULT]
    assert (model.repo, model.graph) == ("onnx-community/bge-reranker-v2-m3-ONNX", "onnx/model_int8.onnx")


def test_nothing_is_scored_without_loading_when_there_are_no_passages() -> None:
    assert rerank.LocalReranker(rerank.MODELS[rerank.DEFAULT]).score("anything", []) == []


class _Enc:
    def __init__(self, ids: list[int]) -> None:
        self.ids = ids
        self.attention_mask = [1] * len(ids)
        self.type_ids = [0] * len(ids)


class _FakeTokenizer:
    """One token per word of the pair, the question first; no padding of its own."""

    def encode_batch(self, pairs: list[tuple[str, str]]) -> list[_Enc]:
        return [_Enc([len(w) for w in f"{q} {p}".split()]) for q, p in pairs]


class _FakeSession:
    """A logit that depends on a row's real tokens only, as a masked model's does; records each batch's width."""

    def __init__(self) -> None:
        self.widths: list[int] = []

    def run(self, _outputs: object, feed: dict[str, NDArray[np.int64]]) -> list[NDArray[np.floating]]:
        ids, mask = feed["input_ids"], feed["attention_mask"]
        self.widths.append(ids.shape[1])
        return [((ids * mask).sum(axis=1) % 7 - 3.0).reshape(-1, 1)]


def _reranker(batch: int) -> tuple[rerank.LocalReranker, _FakeSession]:
    reranker = rerank.LocalReranker(rerank.MODELS[rerank.DEFAULT], batch=batch)
    session = _FakeSession()
    reranker._loaded = cast(
        "tuple[Tokenizer, InferenceSession, frozenset[str], int]",
        (_FakeTokenizer(), session, frozenset({"input_ids", "attention_mask"}), 1),
    )
    return reranker, session


PASSAGES = ["a bb ccc " * n for n in (9, 1, 5, 2, 12, 3, 7)]


def test_a_passages_score_does_not_depend_on_its_neighbours_in_the_batch() -> None:
    """Sorting by length and padding per batch change no score: each equals the passage scored alone."""
    reranker, _ = _reranker(batch=3)
    together = reranker.score("which one", PASSAGES)
    alone = [reranker.score("which one", [p])[0] for p in PASSAGES]
    assert together == pytest.approx(alone)


def test_a_batch_is_padded_to_its_own_longest_pair_and_short_pairs_batch_together() -> None:
    reranker, session = _reranker(batch=3)
    reranker.score("which one", PASSAGES)
    lengths = sorted(len(f"which one {p}".split()) for p in PASSAGES)
    assert session.widths == [lengths[2], lengths[5], lengths[6]]


@pytest.mark.parametrize(
    ("machine", "variant"),
    [("x86_64", "avx512_vnni"), ("AMD64", "avx512_vnni"), ("arm64", "arm64"), ("aarch64", "arm64"), ("ARM64", "arm64")],
)
def test_the_first_stage_graph_is_picked_by_the_cpu_family(machine: str, variant: str) -> None:
    """x86-64 reads the VNNI build, Apple Silicon and ARM Linux the arm64 one; a single-graph model ignores the family."""
    assert rerank.MODELS["mmarco-mminilm"].graph_file(machine) == f"onnx/model_qint8_{variant}.onnx"
    assert rerank.MODELS[rerank.DEFAULT].graph_file(machine) == "onnx/model_int8.onnx"


def test_the_graph_is_picked_for_this_machine_by_default(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("platform.machine", lambda: "arm64")
    assert rerank.MODELS["mmarco-mminilm"].graph_file() == "onnx/model_qint8_arm64.onnx"
    monkeypatch.setattr("platform.machine", lambda: "x86_64")
    assert rerank.MODELS["mmarco-mminilm"].graph_file() == "onnx/model_qint8_avx512_vnni.onnx"


def test_the_tokenizer_parses_once_ahead_of_the_session_and_the_session_open_does_not_parse_it_again(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Serve parses the tokenizers before it is ready (a parse holds the GIL for most of a second); the warm-up
    that opens the session after ready must find it parsed, so it holds the event loop for nothing."""
    import huggingface_hub  # noqa: PLC0415
    import onnxruntime  # noqa: PLC0415

    class _Session:
        def __init__(self, *_args: object, **_kwargs: object) -> None:
            pass

        def get_inputs(self) -> list[object]:
            return []

    parses: list[int] = []
    reranker = rerank.LocalReranker(rerank.MODELS[rerank.DEFAULT])
    monkeypatch.setattr(reranker, "_parse_tokenizer", lambda: (parses.append(1), (_FakeTokenizer(), 1))[1])
    monkeypatch.setattr(huggingface_hub, "hf_hub_download", lambda *_a, **_k: str(tmp_path / "graph.onnx"))
    monkeypatch.setattr(onnxruntime, "InferenceSession", _Session)
    monkeypatch.setattr(rerank, "models_faked", lambda: False)
    monkeypatch.setattr(rerank, "_rerankers", {rerank.DEFAULT: reranker})

    rerank.load_tokenizers([rerank.DEFAULT])
    assert parses == [1]
    reranker.load()  # what the warm-up does after ready
    reranker.load_tokenizer()
    assert parses == [1]
