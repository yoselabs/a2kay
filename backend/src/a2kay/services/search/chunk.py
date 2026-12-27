"""Markdown chunking for search (ADR 0023): a2kay's window sizes over any-markdown's chunker.

Heading-aware, overlapping ~1100-char windows; each chunk carries its 1-indexed start line
(``file:line`` hits, graph-join), the headings above it and the section ``read(ref, section)``
opens on it. A line too long for one read part (:data:`~a2kay.core.vault.sections.PART_BYTES` wire
bytes) gives its chunks character ids, so a hit deep in a one-line transcript opens there.
Distilled overlays are excluded upstream (see ``iter_indexable``).
"""

from __future__ import annotations

from any_markdown import Chunk, Markdown

from a2kay.core.vault.sections import PART_BYTES, wire_len

CHUNK_CHARS = 1100
CHUNK_OVERLAP = 150


def chunk_markdown(text: str) -> list[Chunk]:
    """Split ``text`` into heading-aware, overlapping chunks."""
    return Markdown(text).chunks(size=CHUNK_CHARS, overlap=CHUNK_OVERLAP, part=PART_BYTES, measure=wire_len)


__all__ = ["CHUNK_CHARS", "CHUNK_OVERLAP", "Chunk", "chunk_markdown"]
