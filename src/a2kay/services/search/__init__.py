"""Native DuckDB hybrid search (ADR 0023): local embeddings + cosine scan + FTS + RRF."""

from __future__ import annotations

from a2kay.services.search.index import BuildStats, SearchStore
from a2kay.services.search.query import Hit, search

__all__ = ["BuildStats", "Hit", "SearchStore", "search"]
