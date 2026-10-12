# ruff: noqa: INP001, PLC0415, T201, TRY300 — a build-stage script: lazy heavy imports, progress on stdout
"""Bake every offline asset a2kay needs at runtime into the image (ADR 0023).

The deployable container is network-isolated at runtime, so the embedding model
and the reranker must be present on disk before serving (document conversion needs
no model since convert-md dropped docling, its design D5), and
the `sqlite-vec` extension (shipped in its wheel) must load into this Python's
`sqlite3` — a build without loadable extensions is caught here, not at first search. Run this in the image BUILD stage; the runtime
stage then loads everything with `HF_HUB_OFFLINE=1` and never reaches the network.

Idempotent and fail-loud: a download error aborts the build rather than shipping a
half-baked image that would fail (loudly, via SearchAssetMissingError) at runtime.

    uv run python scripts/prefetch_assets.py
"""

from __future__ import annotations

import sys

from a2kay.services.search.embed import GGUF_FILE, GGUF_REPO


def _prefetch_embedding_model() -> None:
    from huggingface_hub import hf_hub_download

    print(f"[prefetch] embedding model: {GGUF_REPO}/{GGUF_FILE}", flush=True)
    hf_hub_download(repo_id=GGUF_REPO, filename=GGUF_FILE)


def _prefetch_rerank_model() -> None:
    from transformers import AutoModelForSequenceClassification, AutoTokenizer

    from a2kay.services.search.rerank import DEFAULT, MODELS

    name = MODELS[DEFAULT].name
    print(f"[prefetch] rerank model: {name}", flush=True)
    AutoTokenizer.from_pretrained(name)
    AutoModelForSequenceClassification.from_pretrained(name)


def _check_sqlite_vec() -> None:
    from a2kay.services.search.index import SearchStore

    print("[prefetch] sqlite-vec loads into sqlite3", flush=True)
    SearchStore.open(":memory:").close()  # raises SearchAssetMissingError if it cannot


def main() -> int:
    _prefetch_embedding_model()
    _prefetch_rerank_model()
    _check_sqlite_vec()
    print("[prefetch] all assets baked.", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
