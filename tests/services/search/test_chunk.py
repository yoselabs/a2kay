from __future__ import annotations

from a2kay.core import sections
from a2kay.services.search.chunk import CHUNK_CHARS, Chunk, chunk_markdown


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


def test_every_chunk_reports_the_line_its_text_starts_on() -> None:
    """The line number is what turns a hit into `file:line`, so it has to be exact.

    Computed from a line-start index built once per document (a2kay-z4c); it used to be
    `full_text.count("\n", 0, offset)` per chunk, rescanning the document from the top
    each time. This pins the answer against the document itself, so the faster
    derivation cannot drift from the slower one it replaced.
    """
    sections = [f"## Section {i}\n" + "\n".join(f"body line {i}.{j}" for j in range(120)) for i in range(6)]
    text = "\n\n".join(sections) + "\n"
    lines = text.split("\n")

    chunks = chunk_markdown(text)
    assert len(chunks) > 6, "sections long enough to window, or this proves nothing"
    for chunk in chunks:
        first = chunk.text.split("\n", 1)[0]
        assert lines[chunk.line - 1].endswith(first) or lines[chunk.line - 1] == first, (
            f"chunk claims line {chunk.line} ({lines[chunk.line - 1]!r}) but starts {first!r}"
        )


def test_a_document_with_no_newlines_is_all_line_1() -> None:
    chunks = chunk_markdown("x" * (CHUNK_CHARS * 3))
    assert {c.line for c in chunks} == {1}


def test_a_chunk_names_the_section_read_opens_and_the_headings_above_it() -> None:
    text = "Lead text.\n\n# Harbor\n\n## Sync\n\nMerge with CRDTs.\n\n```\n# not a heading\n```\n\n## Sync\n\nAgain.\n"
    chunks = chunk_markdown(text)

    def holding(words: str) -> Chunk:
        return next(c for c in chunks if words in c.text)

    assert holding("Lead text.").section == "lines:1-1"
    assert holding("Merge with CRDTs.").section == "sync"
    assert holding("Merge with CRDTs.").headings == ("Harbor", "Sync")
    assert holding("not a heading").section == "sync"  # a fenced `#` line opens no section
    assert holding("Again.").section == "sync-2"  # deduped as `read` dedupes it


def test_a_chunk_inside_a_long_line_opens_its_own_window() -> None:
    """A raw transcript is one ~60K-char line: its chunks name the characters they hold, so
    ``read(ref, section)`` opens the hit, not the line's first part (long-line-parts)."""
    text = "## Transcript\n\n" + "слово " * 6000 + "больше 20 штук " + "слово " * 4000 + "\n"
    hit = next(c for c in chunk_markdown(text) if "больше 20 штук" in c.text)
    assert hit.section is not None and hit.section.startswith("lines:3:")
    assert "больше 20 штук" in (sections.section(text, hit.section) or "")
