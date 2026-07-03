"""Local embedding for native search (ADR 0023).

`bge-small-en-v1.5` via `transformers` (already shipped for docling) — CLS-token
pooling + L2-normalize, the BGE recipe. Documents embed raw; queries get the BGE
instruction prefix. No embedding API, no network at query time: the model weights
are a baked image asset. A missing model fails loud (``SearchAssetMissingError``)
rather than triggering a download in the request path.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from a2kay.core.typed_errors import SearchAssetMissingError

if TYPE_CHECKING:
    import numpy as np

MODEL_NAME = "BAAI/bge-small-en-v1.5"
EMBED_DIM = 384
_QUERY_PREFIX = "Represent this sentence for searching relevant passages: "
_BATCH = 64
_MAX_TOKENS = 512

_tokenizer = None
_model = None


def _ensure_model() -> None:
    """Lazily load the tokenizer + model once. Fail loud if unavailable offline."""
    global _tokenizer, _model  # noqa: PLW0603 — module-level lazy singleton cache (load once)
    if _model is not None:
        return
    try:
        import os  # noqa: PLC0415 — imported here to set offline env before transformers loads

        # Never reach out to the hub from the request path; the model is a baked
        # asset. If it is not in the local cache this raises instead of downloading.
        os.environ.setdefault("HF_HUB_OFFLINE", "1")
        os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")
        from transformers import AutoModel, AutoTokenizer  # noqa: PLC0415 — heavy, lazy

        _tokenizer = AutoTokenizer.from_pretrained(MODEL_NAME)
        _model = AutoModel.from_pretrained(MODEL_NAME)
        _model.eval()
    except Exception as exc:
        msg = f"embedding model {MODEL_NAME!r} could not be loaded offline (bake it into the image): {exc}"
        raise SearchAssetMissingError(msg) from exc


def _encode(texts: list[str]) -> np.ndarray:
    import numpy as np  # noqa: PLC0415
    import torch  # noqa: PLC0415

    _ensure_model()
    tok, model = _tokenizer, _model
    assert tok is not None and model is not None  # _ensure_model guarantees this
    out: list[np.ndarray] = []
    with torch.no_grad():
        for i in range(0, len(texts), _BATCH):
            batch = texts[i : i + _BATCH]
            enc = tok(batch, padding=True, truncation=True, max_length=_MAX_TOKENS, return_tensors="pt")
            hidden = model(**enc).last_hidden_state[:, 0]  # CLS token (BGE recipe)
            hidden = torch.nn.functional.normalize(hidden, p=2, dim=1)
            out.append(hidden.cpu().numpy().astype("float32"))
    if not out:
        return np.zeros((0, EMBED_DIM), dtype="float32")
    return np.vstack(out)


def embed_documents(texts: list[str]) -> list[list[float]]:
    """Embed passages for indexing. Returns one ``EMBED_DIM`` vector per text."""
    return [row.tolist() for row in _encode(texts)]


def embed_query(text: str) -> list[float]:
    """Embed a search query (BGE instruction prefix applied)."""
    return _encode([_QUERY_PREFIX + text])[0].tolist()
