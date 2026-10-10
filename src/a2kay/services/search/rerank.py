"""Cross-encoder reranking for the related tier — a2kay policy over a local model (find-fuzzy-tier).

A reranker reads the query and one passage together and says how well the passage
answers it, which two independent rank lists (BM25, cosine) cannot. It is the same
class of model as the embedder already in the engine: non-generative, local, no API.

a2kay owns the model *choice* and its prompt recipe here; the mechanism (load once,
lazily, offline; score pairs in batches on the fastest device) sits in
:class:`LocalReranker`, shaped like ``anyembed.LocalEmbedder`` so it can move to the
shelf as ``anyrerank`` when a second consumer appears. A missing model fails loud as
``SearchAssetMissingError``, as the embedder does.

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
import threading
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from a2kay.core.typed_errors import SearchAssetMissingError
from a2kay.services.search.embed import models_faked

if TYPE_CHECKING:
    from collections.abc import Sequence


@dataclass(frozen=True)
class RerankModel:
    """One reranker and the text recipe it was trained on."""

    name: str
    #: Prompt around the pair, for a model trained as a judged chat turn; plain pair otherwise.
    template: str | None = None
    #: Question and passage together. At least the long embedder's limit, so the reranker
    #: reads every passage whole, as the embedder does.
    max_tokens: int = 2048


#: Qwen3-Reranker as a sequence classifier (the yes/no head folded into one logit).
_QWEN_TEMPLATE = (
    "<|im_start|>system\nJudge whether the Document meets the requirements based on the Query and the Instruct "
    'provided. Note that the answer can only be "yes" or "no".<|im_end|>\n<|im_start|>user\n'
    "<Instruct>: Given a question, retrieve notes from a personal knowledge base that answer it\n"
    "<Query>: {query}\n<Document>: {doc}<|im_end|>\n<|im_start|>assistant\n<think>\n\n</think>\n\n"
)

MODELS = {
    "bge-reranker-v2-m3": RerankModel("BAAI/bge-reranker-v2-m3"),
    "qwen3-reranker-0.6b": RerankModel("tomaarsen/Qwen3-Reranker-0.6B-seq-cls", template=_QWEN_TEMPLATE),
}
#: The reranker a2kay ships. Apache-2.0, EN + RU.
DEFAULT = "bge-reranker-v2-m3"


class LocalReranker:
    """A local `transformers` cross-encoder: P(relevant) per (query, passage)."""

    def __init__(self, model: RerankModel, *, batch: int = 16, offline: bool = True) -> None:
        self.model = model
        self._batch = batch
        self._offline = offline
        self._lock = threading.Lock()
        #: Held while the model runs: two threads in one model at once is not supported.
        self._run = threading.Lock()
        self._loaded: tuple[Any, Any, str] | None = None

    def load(self) -> None:
        """Load the model now (blocking), if it is not loaded."""
        self._ensure()

    def _ensure(self) -> tuple[Any, Any, str]:
        with self._lock:
            if self._loaded is not None:
                return self._loaded
            try:
                if self._offline:
                    os.environ.setdefault("HF_HUB_OFFLINE", "1")
                    os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")
                import torch  # noqa: PLC0415 — heavy, lazy
                from transformers import AutoModelForSequenceClassification, AutoTokenizer  # noqa: PLC0415 — heavy, lazy

                device = "mps" if torch.backends.mps.is_available() else "cpu"
                dtype = torch.float16 if device == "mps" else torch.float32
                tok: Any = AutoTokenizer.from_pretrained(self.model.name)
                net: Any = AutoModelForSequenceClassification.from_pretrained(self.model.name, dtype=dtype).to(device)
                if net.config.pad_token_id is None:
                    net.config.pad_token_id = tok.pad_token_id
                net.eval()
            except Exception as exc:
                msg = f"rerank model {self.model.name!r} could not be loaded (offline={self._offline}): {exc}"
                raise SearchAssetMissingError(msg, details={"asset": "rerank_model"}) from exc
            self._loaded = (tok, net, device)
            return self._loaded

    def score(self, query: str, passages: Sequence[str]) -> list[float]:
        """P(relevant) of each passage to ``query``, in the passages' order.

        Called from worker threads (a ``find`` each); one at a time on the one model.
        """
        if not passages:
            return []
        import torch  # noqa: PLC0415 — heavy, lazy

        tok, net, device = self._ensure()
        out: list[float] = []
        with self._run, torch.no_grad():
            for i in range(0, len(passages), self._batch):
                chunk = list(passages[i : i + self._batch])
                limits = {"padding": True, "max_length": self.model.max_tokens, "return_tensors": "pt"}
                if self.model.template is not None:
                    enc: Any = tok([self.model.template.format(query=query, doc=p) for p in chunk], truncation=True, **limits)
                else:  # a plain pair: the passage is what gets cut, never the question
                    enc = tok([query] * len(chunk), chunk, truncation="only_second", **limits)
                logits: Any = net(**{k: v.to(device) for k, v in enc.items()}).logits
                values: list[float] = logits.view(-1).float().cpu().tolist()
                out.extend(_sigmoid(x) for x in values)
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
