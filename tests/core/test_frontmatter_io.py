from __future__ import annotations

from pathlib import Path

import pytest

from a2kay.core import frontmatter_io as fmio

SAMPLE = """---
id: P136
type: project
title: a2kay
tags:
  - kb
  - mcp
---
# a2kay

body line one
body line two
"""


def test_parse_roundtrip_preserves_keys_and_body() -> None:
    doc = fmio.parse(SAMPLE)
    assert doc.frontmatter["id"] == "P136"
    assert doc.frontmatter["type"] == "project"
    assert doc.frontmatter["tags"] == ["kb", "mcp"]
    assert doc.body.startswith("# a2kay")
    assert "body line one" in doc.body


def test_parse_no_frontmatter_returns_empty_dict() -> None:
    doc = fmio.parse("just body\nno fence\n")
    assert doc.frontmatter == {}
    assert doc.body == "just body\nno fence\n"


def test_parse_unclosed_fence_raises() -> None:
    with pytest.raises(fmio.FrontmatterError, match="unclosed"):
        fmio.parse("---\nid: x\nno closing fence ever\n")


def test_parse_non_mapping_raises() -> None:
    with pytest.raises(fmio.FrontmatterError, match="mapping"):
        fmio.parse("---\n- not a mapping\n---\nbody\n")


def test_dump_roundtrip(tmp_path: Path) -> None:
    doc = fmio.parse(SAMPLE)
    out = fmio.dump(doc)
    again = fmio.parse(out)
    assert again.frontmatter == doc.frontmatter
    assert again.body == doc.body


def test_write_is_atomic_and_creates_parents(tmp_path: Path) -> None:
    target = tmp_path / "nested" / "deep" / "entity.md"
    doc = fmio.Document(frontmatter={"id": "x", "type": "note"}, body="hello\n")
    fmio.write(target, doc)
    assert target.exists()
    again = fmio.read(target)
    assert again.frontmatter == {"id": "x", "type": "note"}
    assert again.body == "hello\n"
    # No stray tempfile left behind.
    leftovers = list(target.parent.glob(".entity.md.*.tmp"))
    assert leftovers == []


def test_dump_omits_fence_when_no_frontmatter() -> None:
    doc = fmio.Document(frontmatter={}, body="just body\n")
    assert fmio.dump(doc) == "just body\n"
