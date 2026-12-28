from __future__ import annotations

import math
import platform
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from any_proc.cpus import available_cpus

from a2kay.core.typed_errors import SearchAssetMissingError
from a2kay.services.search.embed import models_faked
from a2kay.services.search.hub_cache import hub_cache_dir

if TYPE_CHECKING:
    from collections.abc import Sequence

    import numpy as np
    from numpy.typing import NDArray
    from onnxruntime import InferenceSession
    from tokenizers import Tokenizer


@dataclass(frozen=True)
class RerankModel:
    """One cross-encoder as an ONNX export: its repository and the files a load reads from it."""

    repo: str
    graph: str
    tokenizer: str = "tokenizer.json"
    max_tokens: int = 512
    warm_pairs: int = 16

    def graph_file(self, machine: str | None = None) -> str:
        return self.graph.format(arch=arch(machine))


ARCHS = ("arm64", "avx512_vnni")


def arch(machine: str | None = None) -> str:
    name = (platform.machine() if machine is None else machine).lower()
    return "arm64" if name in {"arm64", "aarch64"} else "avx512_vnni"


MODELS = {
    "bge-reranker-v2-m3": RerankModel("onnx-community/bge-reranker-v2-m3-ONNX", "onnx/model_int8.onnx", max_tokens=256, warm_pairs=12),
    "mmarco-mminilm": RerankModel(
        "cross-encoder/mmarco-mMiniLMv2-L12-H384-v1", "onnx/model_qint8_{arch}.onnx", max_tokens=256, warm_pairs=30
    ),
}
DEFAULT = "bge-reranker-v2-m3"

MAX_THREADS = 4
_PAD = "<pad>"


class LocalReranker:
    def __init__(self, model: RerankModel, *, batch: int = 16, offline: bool = True) -> None:
        self.model = model
        self._batch = batch
        self._offline = offline
        self._lock = threading.Lock()
        self._run = threading.Lock()
        self._loaded: tuple[Tokenizer, InferenceSession, frozenset[str], int] | None = None
        self._tokenizer: tuple[Tokenizer, int] | None = None
        self._tokenizer_lock = threading.Lock()

    def load_tokenizer(self) -> None:
        _ = self._tokenizer_parsed()

    def _tokenizer_parsed(self) -> tuple[Tokenizer, int]:
        with self._tokenizer_lock:
            if self._tokenizer is None:
                try:
                    self._tokenizer = self._parse_tokenizer()
                except Exception as exc:
                    msg = f"rerank model {self.model.repo!r} could not be loaded (offline={self._offline}): {exc}"
                    raise SearchAssetMissingError(msg, details={"asset": "rerank_model"}) from exc
            return self._tokenizer

    def _parse_tokenizer(self) -> tuple[Tokenizer, int]:
        from huggingface_hub import hf_hub_download  # noqa: PLC0415
        from tokenizers import Tokenizer  # noqa: PLC0415

        m = self.model
        path = hf_hub_download(m.repo, m.tokenizer, cache_dir=hub_cache_dir(), local_files_only=self._offline)
        tok = Tokenizer.from_file(path)
        tok.enable_truncation(max_length=m.max_tokens, strategy="longest_first")
        pad_id: int | None = tok.token_to_id(_PAD)
        return tok, 0 if pad_id is None else pad_id

    def load(self) -> None:
        _ = self._ensure()

    def _ensure(self) -> tuple[Tokenizer, InferenceSession, frozenset[str], int]:
        with self._lock:
            if self._loaded is not None:
                return self._loaded
            try:
                self._loaded = self._open()
            except Exception as exc:
                msg = f"rerank model {self.model.repo!r} could not be loaded (offline={self._offline}): {exc}"
                raise SearchAssetMissingError(msg, details={"asset": "rerank_model"}) from exc
            return self._loaded

    def _open(self) -> tuple[Tokenizer, InferenceSession, frozenset[str], int]:
        import onnxruntime as ort  # noqa: PLC0415
        from huggingface_hub import hf_hub_download  # noqa: PLC0415

        m = self.model
        graph = Path(hf_hub_download(m.repo, m.graph_file(), cache_dir=hub_cache_dir(), local_files_only=self._offline))
        tok, pad_id = self._tokenizer_parsed()
        options = ort.SessionOptions()
        options.intra_op_num_threads = min(MAX_THREADS, available_cpus())
        options.inter_op_num_threads = 1
        session = ort.InferenceSession(str(graph), options, providers=["CPUExecutionProvider"])
        return tok, session, frozenset(i.name for i in session.get_inputs()), pad_id

    def score(self, query: str, passages: Sequence[str]) -> list[float]:
        if not passages:
            return []
        import numpy as np  # noqa: PLC0415

        tok, session, inputs, pad = self._ensure()
        encs = tok.encode_batch([(query, p) for p in passages])
        ids: list[list[int]] = [e.ids for e in encs]
        lengths = [len(row) for row in ids]
        order = sorted(range(len(encs)), key=lengths.__getitem__)
        scores = [0.0] * len(encs)
        with self._run:
            for i in range(0, len(order), self._batch):
                idx = order[i : i + self._batch]
                width = max(lengths[j] for j in idx)
                feed = {
                    "input_ids": _pad([encs[j].ids for j in idx], width, pad),
                    "attention_mask": _pad([encs[j].attention_mask for j in idx], width, 0),
                }
                if "token_type_ids" in inputs:
                    feed["token_type_ids"] = _pad([encs[j].type_ids for j in idx], width, 0)
                result = session.run(None, feed)
                logits = np.asarray(result[0]).reshape(len(idx), -1)[:, 0]
                for j, x in zip(idx, logits, strict=True):
                    scores[j] = _sigmoid(float(x))
        return scores


def _pad(rows: list[list[int]], width: int, value: int) -> NDArray[np.int64]:
    import numpy as np  # noqa: PLC0415

    out = np.full((len(rows), width), value, dtype=np.int64)
    for k, row in enumerate(rows):
        out[k, : len(row)] = row
    return out


def _sigmoid(x: float) -> float:
    return 1.0 / (1.0 + math.exp(-x))


_rerankers: dict[str, LocalReranker] = {}
_warming: set[str] = set()
_warmed: set[str] = set()
_failed: set[str] = set()


def _reranker(model: str) -> LocalReranker:
    reranker = _rerankers.get(model)
    if reranker is None:
        reranker = _rerankers.setdefault(model, LocalReranker(MODELS[model]))
    return reranker


def score(query: str, passages: Sequence[str], model: str = DEFAULT) -> list[float]:
    if models_faked():
        return [0.5] * len(passages)
    return _reranker(model).score(query, passages)


def load_tokenizers(models: Sequence[str]) -> None:
    if models_faked():
        return
    for model in models:
        _reranker(model).load_tokenizer()


def load(model: str = DEFAULT) -> None:
    if models_faked():
        return
    _reranker(model).load()


def expect(model: str = DEFAULT) -> None:
    _warming.add(model)


def release(model: str = DEFAULT) -> None:
    _warming.discard(model)


def warmed(model: str = DEFAULT) -> bool:
    return model in _warmed and model not in _failed


def warming(model: str = DEFAULT) -> bool:
    return model in _warming


_WARM_QUERY = "what did Robin Vale decide about the Acme renewal"
_WARM_PASSAGE = "Robin Vale and the Acme team met at Zephyr House to settle the renewal, the budget and who owns the next review. " * 12


def warm(model: str = DEFAULT) -> None:
    try:
        load(model)
        _ = score(_WARM_QUERY, [_WARM_PASSAGE] * MODELS[model].warm_pairs, model)
        _failed.discard(model)
        _warmed.add(model)
    except BaseException:
        _failed.add(model)
        raise
    finally:
        release(model)


def status(models: Sequence[str]) -> dict[str, object]:
    if not models:
        return {"state": "off", "models": []}
    if any(m in _failed for m in models):
        state = "failed"
    elif all(m in _warmed for m in models):
        state = "ready"
    else:
        state = "warming"
    return {"state": state, "models": list(models)}
