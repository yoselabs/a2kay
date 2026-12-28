from __future__ import annotations

from any_markdown import Chunk, Markdown

from a2kay.core.vault.sections import PART_BYTES, wire_len

CHUNK_CHARS = 1100
CHUNK_OVERLAP = 150


def chunk_markdown(text: str) -> list[Chunk]:
    return Markdown(text).chunks(size=CHUNK_CHARS, overlap=CHUNK_OVERLAP, part=PART_BYTES, measure=wire_len)


__all__ = ["CHUNK_CHARS", "CHUNK_OVERLAP", "Chunk", "chunk_markdown"]
