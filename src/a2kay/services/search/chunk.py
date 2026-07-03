"""Markdown chunking for search (ADR 0023).

Heading-aware: split on markdown ATX headings, then pack each section into
overlapping ~1100-char windows so a long section becomes several retrievable
chunks. Each chunk records its 1-indexed starting line for `file:line` hits and
graph-join. Distilled overlays are excluded upstream (see ``iter_indexable``).
"""

from __future__ import annotations

import re
from dataclasses import dataclass

_HEADING_RE = re.compile(r"^#{1,6}\s", re.MULTILINE)
CHUNK_CHARS = 1100
CHUNK_OVERLAP = 150


@dataclass(frozen=True)
class Chunk:
    line: int
    text: str


def _windows(segment: str, base_offset: int, full_text: str) -> list[Chunk]:
    chunks: list[Chunk] = []
    start = 0
    n = len(segment)
    while start < n:
        end = min(start + CHUNK_CHARS, n)
        piece = segment[start:end].strip()
        if piece:
            abs_start = base_offset + start
            line = full_text.count("\n", 0, abs_start) + 1
            chunks.append(Chunk(line=line, text=piece))
        if end == n:
            break
        start = end - CHUNK_OVERLAP
    return chunks


def chunk_markdown(text: str) -> list[Chunk]:
    """Split ``text`` into heading-aware, overlapping chunks."""
    if not text.strip():
        return []
    # Section boundaries at each heading start; first section is any preamble.
    bounds = [m.start() for m in _HEADING_RE.finditer(text)]
    spans: list[tuple[int, int]] = []
    if not bounds or bounds[0] != 0:
        spans.append((0, bounds[0] if bounds else len(text)))
    for i, b in enumerate(bounds):
        nxt = bounds[i + 1] if i + 1 < len(bounds) else len(text)
        spans.append((b, nxt))

    out: list[Chunk] = []
    for s, e in spans:
        out.extend(_windows(text[s:e], s, text))
    return out
