"""Markdown chunking for search (ADR 0023).

Heading-aware: split on markdown ATX headings, then pack each section into
overlapping ~1100-char windows so a long section becomes several retrievable
chunks. Each chunk records its 1-indexed starting line for `file:line` hits and
graph-join, the id of the section it sits in (the id ``read(ref, section)`` takes:
a heading slug, or ``lines:A-B`` outside any heading) and the heading path above it —
what a passage names and what a chunk's context header says. Distilled overlays are
excluded upstream (see ``iter_indexable``).
"""

from __future__ import annotations

import re
from bisect import bisect_right
from dataclasses import dataclass

from a2kay.core.sections import Section, outline

_HEADING_RE = re.compile(r"^#{1,6}\s", re.MULTILINE)
CHUNK_CHARS = 1100
CHUNK_OVERLAP = 150


@dataclass(frozen=True)
class Chunk:
    line: int
    text: str
    #: The section ``read(ref, section)`` opens on this chunk.
    section: str | None = None
    #: The headings above the chunk, outermost first.
    headings: tuple[str, ...] = ()


def _line_starts(text: str) -> list[int]:
    """Offset of each line's first character, ascending — the index a bisect reads.

    Built once per document. Each chunk used to recover its line with
    ``full_text.count("\n", 0, abs_start)``, which rescans the document from the top
    per chunk: O(document x chunks), and chunks grow with the document.
    """
    starts = [0]
    idx = text.find("\n")
    while idx != -1:
        starts.append(idx + 1)
        idx = text.find("\n", idx + 1)
    return starts


def _windows(segment: str, base_offset: int, line_starts: list[int], sections: list[Section]) -> list[Chunk]:
    chunks: list[Chunk] = []
    start = 0
    n = len(segment)
    while start < n:
        end = min(start + CHUNK_CHARS, n)
        piece = segment[start:end].strip()
        if piece:
            # 1-indexed: the count of line starts at or before this offset.
            line = bisect_right(line_starts, base_offset + start)
            around = [s for s in sections if s.start <= base_offset + start < s.end]
            last = line + piece.count("\n")
            section = around[-1].id if around else f"lines:{line}-{last}"
            chunks.append(Chunk(line=line, text=piece, section=section, headings=tuple(s.heading for s in around)))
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

    line_starts = _line_starts(text)
    sections = outline(text)  # document order: an enclosing section comes before what it holds
    out: list[Chunk] = []
    for s, e in spans:
        out.extend(_windows(text[s:e], s, line_starts, sections))
    return out
