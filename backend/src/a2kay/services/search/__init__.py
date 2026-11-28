"""Native SQLite hybrid search (ADR 0023): local embeddings + sqlite-vec cosine scan + FTS5 + RRF."""

from __future__ import annotations

from a2kay.services.search.index import BuildStats, SearchStore
from a2kay.services.search.query import Hit, Results, search, wants_vector

__all__ = ["BuildStats", "Hit", "Results", "SearchStore", "search", "wants_vector"]
