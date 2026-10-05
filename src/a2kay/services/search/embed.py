"""Local embedding for native search — a2kay policy over the `anyembed` package (ADR 0023).

a2kay's choice of model is `bge-small-en-v1.5` (already shipped for docling), the BGE
recipe. The embedding mechanism (load, encode, pool, normalize) lives in
`anyembed.LocalEmbedder`; a2kay owns two things here: the model *choice*
(`MODEL_NAME`/`EMBED_DIM`/the BGE query prefix) and translating `anyembed`'s
`AnyEmbedError` into a2kay's `SearchAssetMissingError` at the seam (fail loud on a
missing baked model rather than a request-path download).

The `(MODEL_NAME, EMBED_DIM)` pair is the state boundary: the search index stores
`EMBED_DIM` float32 vectors, so a model/dim change means the index must be rebuilt.

Spike (find-fuzzy-tier, E4): :func:`select` swaps in another candidate for one eval run.
``anyembed`` pools the CLS token on the CPU only; a candidate that pools the last token
(Qwen3-Embedding) runs through :class:`_Candidate` here, on the GPU when there is one.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Any, Literal

from anyembed import AnyEmbedError, LocalEmbedder

from a2kay.core.typed_errors import SearchAssetMissingError

MODEL_NAME = "BAAI/bge-small-en-v1.5"
EMBED_DIM = 384
_QUERY_PREFIX = "Represent this sentence for searching relevant passages: "

_embedder: Any = LocalEmbedder(model_name=MODEL_NAME, dim=EMBED_DIM, query_prefix=_QUERY_PREFIX)


@dataclass(frozen=True)
class Candidate:
    name: str
    dim: int
    pooling: Literal["cls", "last"] = "cls"
    query_prefix: str = ""


_BGE_EN = "Represent this sentence for searching relevant passages: "
CANDIDATES = {
    "bge-small-en-v1.5": Candidate("BAAI/bge-small-en-v1.5", 384, query_prefix=_BGE_EN),
    "bge-base-en-v1.5": Candidate("BAAI/bge-base-en-v1.5", 768, query_prefix=_BGE_EN),
    "bge-m3": Candidate("BAAI/bge-m3", 1024),
    "qwen3-embedding-0.6b": Candidate(
        "Qwen/Qwen3-Embedding-0.6B",
        1024,
        pooling="last",
        query_prefix="Instruct: Given a question, retrieve notes from a personal knowledge base that answer it\nQuery:",
    ),
    "granite-embedding-311m-r2": Candidate("ibm-granite/granite-embedding-311m-multilingual-r2", 768),
}


class _Candidate:
    """A transformers embedder with CLS or last-token pooling, on MPS when available."""

    def __init__(self, spec: Candidate, *, batch: int = 16, max_tokens: int = 512) -> None:
        self.spec = spec
        self._batch = batch
        self._max_tokens = max_tokens
        self._loaded: tuple[Any, Any, str] | None = None

    def _ensure(self) -> tuple[Any, Any, str]:
        if self._loaded is None:
            os.environ.setdefault("HF_HUB_OFFLINE", "1")
            import torch  # noqa: PLC0415 — heavy, lazy
            from transformers import AutoModel, AutoTokenizer  # noqa: PLC0415 — heavy, lazy

            device = "mps" if torch.backends.mps.is_available() else "cpu"
            dtype = torch.float16 if device == "mps" else torch.float32
            tok: Any = AutoTokenizer.from_pretrained(self.spec.name, padding_side="left" if self.spec.pooling == "last" else "right")
            net: Any = AutoModel.from_pretrained(self.spec.name, dtype=dtype).to(device)
            net.eval()
            self._loaded = (tok, net, device)
        return self._loaded

    def _encode(self, texts: list[str]) -> list[list[float]]:
        import torch  # noqa: PLC0415 — heavy, lazy

        tok, net, device = self._ensure()
        out: list[list[float]] = []
        with torch.no_grad():
            for i in range(0, len(texts), self._batch):
                enc: Any = tok(texts[i : i + self._batch], padding=True, truncation=True, max_length=self._max_tokens, return_tensors="pt")
                hidden: Any = net(**{k: v.to(device) for k, v in enc.items()}).last_hidden_state
                pooled: Any = hidden[:, -1] if self.spec.pooling == "last" else hidden[:, 0]
                pooled = torch.nn.functional.normalize(pooled.float(), p=2, dim=1)
                out.extend(pooled.cpu().tolist())
        return out

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return self._encode(texts)

    def embed_query(self, text: str) -> list[float]:
        return self._encode([self.spec.query_prefix + text])[0]


def select(name: str) -> None:
    """Use candidate ``name`` (a key of :data:`CANDIDATES`) for this process — the eval's E4 knob."""
    global MODEL_NAME, EMBED_DIM, _embedder
    spec = CANDIDATES[name]
    MODEL_NAME, EMBED_DIM, _embedder = spec.name, spec.dim, _Candidate(spec)


def embed_documents(texts: list[str]) -> list[list[float]]:
    """Embed passages for indexing. Returns one ``EMBED_DIM`` vector per text."""
    try:
        return _embedder.embed_documents(texts)
    except AnyEmbedError as exc:
        raise SearchAssetMissingError(str(exc), details={"asset": "embedding_model"}) from exc


def embed_query(text: str) -> list[float]:
    """Embed a search query (BGE instruction prefix applied)."""
    try:
        return _embedder.embed_query(text)
    except AnyEmbedError as exc:
        raise SearchAssetMissingError(str(exc), details={"asset": "embedding_model"}) from exc
