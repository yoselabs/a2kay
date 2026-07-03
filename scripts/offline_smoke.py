"""Offline-load smoke (ADR 0023 / a2kay-container).

Verifies the search assets load with NO network: the embedding model from the
local HF cache and the DuckDB `vss`/`fts` extensions from the local extension
dir. Run with `HF_HUB_OFFLINE=1` set (the runtime image sets it). A missing asset
surfaces as `SearchAssetMissingError` — the same fail-loud the image relies on.

    HF_HUB_OFFLINE=1 uv run python scripts/offline_smoke.py
"""

from __future__ import annotations

import sys

from a2kay.core.typed_errors import SearchAssetMissingError
from a2kay.services.search import embed
from a2kay.services.search.index import _load_extensions


def main() -> int:
    import duckdb

    try:
        _load_extensions(duckdb.connect())
        print("[smoke] DuckDB vss + fts loaded offline OK", flush=True)
        vec = embed.embed_query("offline smoke check")
        assert len(vec) == embed.EMBED_DIM, "unexpected embedding dim"  # noqa: S101
        print(f"[smoke] embedding model loaded offline OK (dim={embed.EMBED_DIM})", flush=True)
    except SearchAssetMissingError as exc:
        print(f"[smoke] FAIL — baked asset missing: {exc}", file=sys.stderr, flush=True)
        return 1
    print("[smoke] offline assets OK.", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
