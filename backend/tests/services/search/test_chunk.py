"""a2kay's chunk policy reaches the chunker: a line over one read part gets character ids.

The chunker itself is any-markdown's and tested there."""

from __future__ import annotations

from a2kay.core.vault import sections
from a2kay.services.search.chunk import chunk_markdown


def test_a_chunk_inside_a_line_over_a_read_part_names_its_characters() -> None:
    text = "## Transcript\n\n" + "слово " * 6000 + "больше 20 штук " + "слово " * 4000 + "\n"
    hit = next(c for c in chunk_markdown(text) if "больше 20 штук" in c.text)
    assert hit.section is not None and hit.section.startswith("lines:3:")
    assert "больше 20 штук" in (sections.section(text, hit.section) or "")
