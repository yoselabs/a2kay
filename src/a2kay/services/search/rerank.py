"""Cross-encoder reranking for the related tier — a2kay policy over a local model (find-fuzzy-tier).

A reranker reads the query and one passage together and says how well the passage
answers it, which two independent rank lists (BM25, cosine) cannot. It is the same
class of model as the embedder already in the engine: non-generative, local, no API.

a2kay owns the model *choice* here; the mechanism (load once, lazily, offline; score pairs in
batches) sits in :class:`LocalReranker`: the fp32 ONNX export of bge-reranker-v2-m3 on
onnxruntime, tokenized by ``tokenizers``, with no torch and no transformers. Its scores are the
transformers model's to within 3.3e-6, so the ranking is the same
(docs/research/2026-10-rerank-without-torch.md, a2kay-d7za). It can move to the shelf as
``anyrerank`` (that note's §6). A missing model fails loud as ``SearchAssetMissingError``, as
the embedder does.

Under ``serve`` the search-warm service loads it ahead of the first ``find``
(reranker-warmup): it claims the model with :func:`expect` when it starts and loads it with
:func:`warm` once the embedder is up. While that claim stands, :func:`warming` is true and a
``find`` keeps the fused order rather than wait for the load; without a warm service (CLI, tests) the first
:func:`score` loads it inline, as before.

Tests never load it: they replace :func:`score` and :func:`load` (the module-level seams, as
with ``embed.embed_query``). An a2kay a test starts as a child honours ``A2KAY_FAKE_MODELS``
(``embed.FAKE_MODELS_ENV``) instead: :func:`score` then rates every passage alike and
:func:`load` loads nothing.
"""

from __future__ import annotations

import math
import os
import shutil
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

from a2kay.core.typed_errors import SearchAssetMissingError
from a2kay.services.search.embed import models_faked

if TYPE_CHECKING:
    from collections.abc import Sequence


@dataclass(frozen=True)
class RerankModel:
    """One cross-encoder as an ONNX export: its repository and the files a load reads from it."""

    repo: str
    #: The graph, and the weights onnxruntime reads by name from the graph's own folder.
    graph: str
    weights: str
    tokenizer: str = "tokenizer.json"
    #: Question and passage together. At least the long embedder's limit, so the reranker
    #: reads every passage whole, as the embedder does.
    max_tokens: int = 2048


MODELS = {
    # The onnx-community export declares no licence on its card or in its tags (checked
    # 2026-10-21). The model it converts, BAAI/bge-reranker-v2-m3, is Apache-2.0, which allows
    # redistributing a converted copy, and a conversion carries the base model's licence.
    "bge-reranker-v2-m3": RerankModel("onnx-community/bge-reranker-v2-m3-ONNX", "onnx/model.onnx", "onnx/model.onnx_data"),
}
#: The reranker a2kay ships. Apache-2.0 (the base model), EN + RU.
DEFAULT = "bge-reranker-v2-m3"

#: onnxruntime's intra-op threads: the four the research measured, fewer on a smaller machine.
#: More buys little on one ``find``'s ~50 pairs, and the CPU is shared with the embedder.
THREADS = min(4, os.cpu_count() or 1)
#: XLM-RoBERTa's padding token; `tokenizers` pads with id 0 (its `<s>`) unless told.
_PAD = "<pad>"


def beside(graph: Path, weights: Path, root: Path) -> Path:
    """``graph``, in a folder of ``root`` that holds ``weights`` under their own name beside it.

    onnxruntime (1.31 on) reads an ONNX graph's external weights only from the graph's real
    folder. huggingface_hub's shared blob store puts every file in a folder of its own
    (``blobs/<2-hex>/``), so a graph opened from the cache can never read its weights there
    (a2kay-aqku). The pair is hard-linked into one folder per pair of blobs (no second copy of
    gigabytes), copied where a link is refused (another volume), and an older pair's folder is
    removed: a link keeps a blob's bytes alive after the hub cache drops it.
    """
    real_graph, real_weights = Path(os.path.realpath(graph)), Path(os.path.realpath(weights))
    folder = root / f"{real_graph.name[:16]}-{real_weights.name[:16]}"
    folder.mkdir(parents=True, exist_ok=True)
    for real, name in ((real_graph, graph.name), (real_weights, weights.name)):
        target = folder / name
        if target.is_file() and (target.samefile(real) or target.stat().st_size == real.stat().st_size):
            continue
        partial = folder / f".{name}.{os.getpid()}"
        partial.unlink(missing_ok=True)
        try:
            os.link(real, partial)
        except OSError:
            _ = shutil.copyfile(real, partial)
        _ = partial.replace(target)
    for other in root.iterdir():
        if other != folder and other.is_dir():
            shutil.rmtree(other, ignore_errors=True)
    return folder / graph.name


class LocalReranker:
    """A local ONNX cross-encoder on onnxruntime (CPU): P(relevant) per (query, passage)."""

    def __init__(self, model: RerankModel, *, batch: int = 16, offline: bool = True) -> None:
        self.model = model
        self._batch = batch
        self._offline = offline
        self._lock = threading.Lock()
        #: Held while the model runs: one batch at a time through the one session.
        self._run = threading.Lock()
        self._loaded: tuple[Any, Any, frozenset[str]] | None = None

    def load(self) -> None:
        """Load the model now (blocking), if it is not loaded."""
        _ = self._ensure()

    def _ensure(self) -> tuple[Any, Any, frozenset[str]]:
        with self._lock:
            if self._loaded is not None:
                return self._loaded
            try:
                self._loaded = self._open()
            except Exception as exc:
                msg = f"rerank model {self.model.repo!r} could not be loaded (offline={self._offline}): {exc}"
                raise SearchAssetMissingError(msg, details={"asset": "rerank_model"}) from exc
            return self._loaded

    def _open(self) -> tuple[Any, Any, frozenset[str]]:
        import onnxruntime as ort  # noqa: PLC0415 — heavy, lazy
        from huggingface_hub import hf_hub_download  # noqa: PLC0415
        from tokenizers import Tokenizer  # noqa: PLC0415

        # Lazy: model_cache pins this module's model. Its cache dir is read now, not at import.
        from a2kay.services.search.model_cache import hub_cache_dir  # noqa: PLC0415

        cache = hub_cache_dir()
        m = self.model

        def fetch(name: str) -> Path:
            return Path(hf_hub_download(m.repo, name, cache_dir=cache, local_files_only=self._offline))

        # The weights are refused here by their name rather than by onnxruntime, and the graph is
        # opened from a folder that holds them under the name it reads (a2kay-aqku).
        graph = beside(fetch(m.graph), fetch(m.weights), cache.parent / "a2kay-onnx" / m.repo.replace("/", "--"))
        tok: Any = Tokenizer.from_file(str(fetch(m.tokenizer)))
        # The pair as the model was trained on it: the passage is what gets cut. `longest_first`
        # cuts only the passage while the question is under half the budget (any question a
        # `find` asks); a longer question is cut too, where `only_second` would fail the call.
        tok.enable_truncation(max_length=m.max_tokens, strategy="longest_first")
        pad_id: int | None = tok.token_to_id(_PAD)
        tok.enable_padding(pad_id=0 if pad_id is None else pad_id, pad_token=_PAD)
        options = ort.SessionOptions()
        options.intra_op_num_threads = THREADS
        options.inter_op_num_threads = 1
        session: Any = ort.InferenceSession(str(graph), options, providers=["CPUExecutionProvider"])
        return tok, session, frozenset(i.name for i in session.get_inputs())

    def score(self, query: str, passages: Sequence[str]) -> list[float]:
        """P(relevant) of each passage to ``query``, in the passages' order.

        Called from worker threads (a ``find`` each); one at a time on the one model.
        """
        if not passages:
            return []
        import numpy as np  # noqa: PLC0415 — onnxruntime's own dependency, lazy with it

        tok, session, inputs = self._ensure()
        out: list[float] = []
        with self._run:
            for i in range(0, len(passages), self._batch):
                chunk = list(passages[i : i + self._batch])
                encs: list[Any] = tok.encode_batch([(query, p) for p in chunk])
                feed = {
                    "input_ids": np.array([e.ids for e in encs], dtype=np.int64),
                    "attention_mask": np.array([e.attention_mask for e in encs], dtype=np.int64),
                }
                if "token_type_ids" in inputs:
                    feed["token_type_ids"] = np.array([e.type_ids for e in encs], dtype=np.int64)
                result: list[Any] = session.run(None, feed)
                logits: Any = np.asarray(result[0]).reshape(len(chunk), -1)[:, 0]
                out.extend(_sigmoid(float(x)) for x in logits)
        return out


def _sigmoid(x: float) -> float:
    return 1.0 / (1.0 + math.exp(-x))


_rerankers: dict[str, LocalReranker] = {}
#: Models a warm-up has claimed and not yet finished loading.
_warming: set[str] = set()


def _reranker(model: str) -> LocalReranker:
    reranker = _rerankers.get(model)
    if reranker is None:
        reranker = _rerankers.setdefault(model, LocalReranker(MODELS[model]))
    return reranker


def score(query: str, passages: Sequence[str], model: str = DEFAULT) -> list[float]:
    """P(relevant) of each passage to ``query`` under ``model`` (a key of :data:`MODELS`)."""
    if models_faked():
        return [0.5] * len(passages)
    return _reranker(model).score(query, passages)


def load(model: str = DEFAULT) -> None:
    """Load ``model`` now (blocking); a missing model raises ``SearchAssetMissingError``."""
    if models_faked():
        return
    _reranker(model).load()


def expect(model: str = DEFAULT) -> None:
    """Claim the load of ``model`` for a warm-up: until :func:`warm` or :func:`release`, :func:`warming` is true."""
    _warming.add(model)


def release(model: str = DEFAULT) -> None:
    """Drop the claim: the next :func:`score` loads the model itself."""
    _warming.discard(model)


def warming(model: str = DEFAULT) -> bool:
    """Whether a warm-up holds the load of ``model`` (a ``find`` should not wait on it)."""
    return model in _warming


def warm(model: str = DEFAULT) -> None:
    """Load ``model`` for a warm-up, then drop its claim whether the load succeeded or not."""
    try:
        load(model)
    finally:
        release(model)
