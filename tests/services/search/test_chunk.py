from __future__ import annotations

from a2kay.services.search.chunk import CHUNK_CHARS, chunk_markdown


def test_empty_text_yields_no_chunks() -> None:
    assert chunk_markdown("") == []
    assert chunk_markdown("   \n  ") == []


def test_short_doc_is_one_chunk_at_line_1() -> None:
    chunks = chunk_markdown("# Title\nA short body.\n")
    assert len(chunks) == 1
    assert chunks[0].line == 1
    assert "short body" in chunks[0].text


def test_heading_sections_split() -> None:
    text = "# A\nalpha content\n\n## B\nbravo content\n\n## C\ncharlie content\n"
    chunks = chunk_markdown(text)
    # At least one chunk per heading section.
    assert len(chunks) >= 3
    joined = " ".join(c.text for c in chunks)
    assert "alpha" in joined and "bravo" in joined and "charlie" in joined


def test_long_section_produces_overlapping_windows_with_growing_lines() -> None:
    body = "# Big\n" + ("word " * 1000)  # well over CHUNK_CHARS
    chunks = chunk_markdown(body)
    assert len(chunks) >= 2
    # windows are bounded by CHUNK_CHARS and lines are non-decreasing
    assert all(len(c.text) <= CHUNK_CHARS for c in chunks)
    assert [c.line for c in chunks] == sorted(c.line for c in chunks)
