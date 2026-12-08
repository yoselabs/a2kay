"""Embedding candidates for the retrieval eval's embedder step (find-fuzzy-tier E4).

``python -m evals.retrieval --embedder NAME`` embeds with one of these instead of the
shipped model. ``anyembed`` pools the CLS token on the CPU only; a candidate here pools CLS
or the last token (Qwen3-Embedding) and runs on the GPU when there is one, so a ladder run
takes seconds of embedding, not minutes. The shipped model stays ``embed.MODEL_NAME``.

A candidate runs on torch and transformers, which a2kay does not depend on (a2kay-d7za): add
them for the run, ``uv run --with torch --with transformers python -m evals.retrieval --embedder NAME``.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal, Protocol

from a2kay.services.search import embed

if TYPE_CHECKING:
    from collections.abc import Iterable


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


_Number = float


class _Tensor(Protocol):
    """The slice of a torch tensor the pooling reads."""

    def to(self, device: str, /) -> _Tensor: ...
    def __getitem__(self, key: object, /) -> _Tensor: ...
    def float(self) -> _Tensor: ...
    def cpu(self) -> _Tensor: ...
    def tolist(self) -> list[list[_Number]]: ...


class _Encoding(Protocol):
    def items(self) -> Iterable[tuple[str, _Tensor]]: ...


class _Hidden(Protocol):
    last_hidden_state: _Tensor


class _Tokenizer(Protocol):
    def __call__(self, texts: list[str], *, padding: bool, truncation: bool, max_length: int, return_tensors: str) -> _Encoding: ...


class _Network(Protocol):
    def __call__(self, **inputs: _Tensor) -> _Hidden: ...
    def eval(self) -> object: ...


class _Candidate:
    """A transformers embedder with CLS or last-token pooling, on MPS when available."""

    def __init__(self, spec: Candidate, *, batch: int = 16, max_tokens: int = 512) -> None:
        self.spec = spec
        self._batch = batch
        self._max_tokens = max_tokens
        self._loaded: tuple[_Tokenizer, _Network, str] | None = None

    def _ensure(self) -> tuple[_Tokenizer, _Network, str]:
        if self._loaded is None:
            os.environ.setdefault("HF_HUB_OFFLINE", "1")
            import torch  # noqa: PLC0415 — heavy, lazy
            from transformers import AutoModel, AutoTokenizer  # noqa: PLC0415 — heavy, lazy

            device = "mps" if torch.backends.mps.is_available() else "cpu"
            dtype = torch.float16 if device == "mps" else torch.float32
            tok = AutoTokenizer.from_pretrained(self.spec.name, padding_side="left" if self.spec.pooling == "last" else "right")
            net = AutoModel.from_pretrained(self.spec.name, dtype=dtype).to(device)
            net.eval()
            self._loaded = (tok, net, device)
        return self._loaded

    def _encode(self, texts: list[str]) -> list[list[float]]:
        import torch  # noqa: PLC0415 — heavy, lazy

        tok, net, device = self._ensure()
        out: list[list[float]] = []
        with torch.no_grad():
            for i in range(0, len(texts), self._batch):
                enc = tok(texts[i : i + self._batch], padding=True, truncation=True, max_length=self._max_tokens, return_tensors="pt")
                hidden = net(**{k: v.to(device) for k, v in enc.items()}).last_hidden_state
                pooled = hidden[:, -1] if self.spec.pooling == "last" else hidden[:, 0]
                pooled = torch.nn.functional.normalize(pooled.float(), p=2, dim=1)
                out.extend(pooled.cpu().tolist())
        return out

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return self._encode(texts)

    def embed_query(self, text: str) -> list[float]:
        return self._encode([self.spec.query_prefix + text])[0]


_SLOT = "_embedder"  # `embed`'s private module-level embedder


def select(name: str) -> None:
    """Embed with candidate ``name`` (a key of :data:`CANDIDATES`) for this process.

    Called before any index opens: the built marker and the stored vectors follow it.
    """
    spec = CANDIDATES[name]
    embed.MODEL_NAME, embed.EMBED_DIM = spec.name, spec.dim
    setattr(embed, _SLOT, _Candidate(spec))  # the eval swaps the process's embedder on purpose: a candidate with the same methods
