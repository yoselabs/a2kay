"""Bake every offline asset a2kay needs at runtime into the image (ADR 0023).

The deployable container is network-isolated at runtime, so the embedding model,
the document-conversion models, and the DuckDB `vss`/`fts` extensions must all be
present on disk before serving. Run this in the image BUILD stage; the runtime
stage then loads everything with `HF_HUB_OFFLINE=1` and never reaches the network.

Idempotent and fail-loud: a download error aborts the build rather than shipping a
half-baked image that would fail (loudly, via SearchAssetMissingError) at runtime.

    uv run python scripts/prefetch_assets.py
"""

from __future__ import annotations

import sys

from a2kay.services.search.embed import MODEL_NAME


def _prefetch_embedding_model() -> None:
    from transformers import AutoModel, AutoTokenizer

    print(f"[prefetch] embedding model: {MODEL_NAME}", flush=True)
    AutoTokenizer.from_pretrained(MODEL_NAME)
    AutoModel.from_pretrained(MODEL_NAME)


def _prefetch_duckdb_extensions() -> None:
    import duckdb

    print("[prefetch] DuckDB extensions: vss, fts", flush=True)
    con = duckdb.connect()
    con.execute("INSTALL vss; INSTALL fts;")
    con.close()


def _prefetch_docling_models() -> None:
    # Trigger docling's model artifacts download (layout model etc.). The public
    # helper differs across docling 2.x patch releases; try the documented one and
    # fall back to constructing a converter (which downloads on first use).
    print("[prefetch] docling conversion models", flush=True)
    try:
        from docling.utils.model_downloader import download_models  # type: ignore[import-not-found]

        download_models()
        return
    except Exception as exc:  # noqa: BLE001 — fall back to converter-triggered download
        print(f"[prefetch] model_downloader unavailable ({exc}); falling back to converter init", flush=True)
    from docling.document_converter import DocumentConverter

    DocumentConverter()  # constructs pipelines, pulling model artifacts into the cache


def main() -> int:
    _prefetch_embedding_model()
    _prefetch_duckdb_extensions()
    _prefetch_docling_models()
    print("[prefetch] all assets baked.", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
