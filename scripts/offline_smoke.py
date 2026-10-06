# ruff: noqa: INP001, T201 — a build-stage script: progress on stdout
"""Offline-load smoke (ADR 0023 / a2kay-container, find-fuzzy-tier).

Verifies the search assets load with NO network: the embedding model (the embeddinggemma GGUF)
and the reranker from the local HF cache, and `sqlite-vec` into this Python's `sqlite3`.
Run with `HF_HUB_OFFLINE=1` set (the runtime image sets it). A missing asset surfaces as
`SearchAssetMissingError` — the same fail-loud the image relies on.

    HF_HUB_OFFLINE=1 uv run python scripts/offline_smoke.py
"""

from __future__ import annotations

import sys

from a2kay.core.typed_errors import SearchAssetMissingError
from a2kay.services.search import embed, rerank
from a2kay.services.search.index import SearchStore


def main() -> int:
    try:
        SearchStore.open(":memory:").close()
        print("[smoke] sqlite-vec loaded offline OK", flush=True)
        vec = embed.embed_query("offline smoke check")
        assert len(vec) == embed.EMBED_DIM, "unexpected embedding dim"  # noqa: S101
        print(f"[smoke] embedding model loaded offline OK ({embed.MODEL_NAME}, dim={embed.EMBED_DIM})", flush=True)
        scores = rerank.score("offline smoke check", ["a passage"])
        assert len(scores) == 1, "unexpected rerank output"  # noqa: S101
        print(f"[smoke] rerank model loaded offline OK ({rerank.MODELS[rerank.DEFAULT].name})", flush=True)
    except SearchAssetMissingError as exc:
        print(f"[smoke] FAIL — baked asset missing: {exc}", file=sys.stderr, flush=True)
        return 1
    print("[smoke] offline assets OK.", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
