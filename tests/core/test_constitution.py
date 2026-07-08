"""Tests for the ingestion-constitution parser (ingestion-constitution)."""

from __future__ import annotations

from pathlib import Path

from a2kay.core.constitution import GLOBAL_SCOPE, parse, read

_SAMPLE = """## global

Cross-cutting rule text.

## statements

- Confidence never becomes basis.
- A temporal qualifier folds into content.
"""


def test_parse_splits_global_from_scoped_sections() -> None:
    c = parse(_SAMPLE)
    assert c.global_body is not None
    assert "Cross-cutting rule text." in c.global_body
    assert "statements" in c.sections
    assert "Confidence never becomes basis." in c.sections["statements"]
    # global is isolated, not duplicated into the scoped map.
    assert GLOBAL_SCOPE not in c.sections


def test_parse_multiple_scoped_sections() -> None:
    c = parse("## statements\n\nrule A\n\n## strength\n\nrule B\n")
    assert c.global_body is None
    assert set(c.sections) == {"statements", "strength"}
    assert c.sections["strength"].strip() == "rule B"


def test_parse_empty_or_headingless_is_empty() -> None:
    assert parse("").is_empty
    assert parse("just prose, no headings\n").is_empty


def test_read_absent_file_is_empty(tmp_path: Path) -> None:
    c = read(tmp_path / "nope.md")
    assert c.is_empty
    assert c.global_body is None
    assert c.sections == {}


def test_read_existing_file(tmp_path: Path) -> None:
    p = tmp_path / "constitution.md"
    p.write_text(_SAMPLE, encoding="utf-8")
    c = read(p)
    assert "statements" in c.sections
