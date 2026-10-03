from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from a2kay.core import frontmatter_io as fmio

if TYPE_CHECKING:
    from pathlib import Path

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


COMMENTED = """---
# what this entity is for
id: P136
kind: Project  # inline note the user wrote
tags:
  - kb
---
body
"""


def test_roundtrip_preserves_user_comments() -> None:
    """A comment a human wrote in their own frontmatter survives a write.

    Regression: `parse` used to copy ruamel's CommentedMap into a plain dict,
    which dropped every comment even though the module docstring promised to
    keep them (R187#C5).
    """
    out = fmio.dump(fmio.parse(COMMENTED))
    assert "# what this entity is for" in out
    assert "# inline note the user wrote" in out


def test_roundtrip_preserves_comments_when_a_value_changes() -> None:
    doc = fmio.parse(COMMENTED)
    doc.frontmatter["kind"] = "Research"
    out = fmio.dump(doc)
    assert "# what this entity is for" in out
    assert "kind: Research" in out


def test_plain_dict_frontmatter_still_dumps() -> None:
    """Callers that build a Document from a plain dict keep working."""
    out = fmio.dump(fmio.Document(frontmatter={"id": "P1"}, body="hi\n"))
    assert "id: P1" in out


# --- malformed YAML is a FrontmatterError, not a parser exception (a2kay-wtj) ---
#
# `FrontmatterError` covered the two cases this module detects itself — an
# unclosed fence and a non-mapping document — but the load itself was unguarded,
# so the commonest malformation escaped as a raw ruamel error. Only 4 of 32 call
# sites catch FrontmatterError, and those 4 are precisely the ones meant to keep
# going past one bad file: the gate, the vault walk, feedback, and provenance.
# A single broken file crashed the validation gate with a parser traceback.


@pytest.mark.parametrize(
    ("label", "fm"),
    [
        ("unclosed flow sequence", "title: [unclosed\n"),
        ("tab indentation", "a:\n\tb: 1\n"),
        ("duplicate key", "a: 1\na: 2\n"),
        ("undefined anchor", "a: *nope\n"),
        ("colon inside a plain scalar", "a: b: c\n"),
        ("unclosed quote", "a: 'oops\n"),
    ],
)
def test_malformed_yaml_raises_frontmatter_error(label: str, fm: str) -> None:
    with pytest.raises(fmio.FrontmatterError):
        fmio.parse(f"---\n{fm}---\nbody\n")


def test_the_error_keeps_the_parsers_own_explanation() -> None:
    with pytest.raises(fmio.FrontmatterError) as caught:
        fmio.parse("---\ntitle: [unclosed\n---\nbody\n")
    # The caller's report is only useful if it says where and why.
    assert "line" in str(caught.value).lower()


def test_the_error_is_chained_to_the_parser_error() -> None:
    from ruamel.yaml.error import YAMLError  # noqa: PLC0415 — the cause's type is the assertion

    with pytest.raises(fmio.FrontmatterError) as caught:
        fmio.parse("---\ntitle: [unclosed\n---\nbody\n")
    assert isinstance(caught.value.__cause__, YAMLError)


def test_read_of_a_malformed_file_raises_frontmatter_error(tmp_path: Path) -> None:
    path = tmp_path / "broken.md"
    path.write_text("---\ntitle: [unclosed\n---\nbody\n", encoding="utf-8")
    with pytest.raises(fmio.FrontmatterError):
        fmio.read(path)


def test_a_long_value_with_double_spaces_round_trips() -> None:
    # A wrapped plain scalar folds its line break into one space: a K path holding two
    # spaces came back naming a file that does not exist.
    path = "Researches/028-projects-estimation/projects/eldo/AirCare  Pitch Deck  January  2026-1.pdf"
    doc = fmio.Document(frontmatter={"title": "AirCare  Pitch Deck", "extra": {"k_source": path}}, body="x\n")
    again = fmio.parse(fmio.dump(doc))
    assert again.frontmatter["extra"]["k_source"] == path
    assert again.frontmatter["title"] == "AirCare  Pitch Deck"


def test_a_plain_long_value_keeps_its_style() -> None:
    text = "word " * 30
    dumped = fmio.dump(fmio.Document(frontmatter={"summary": text.strip()}, body=""))
    assert '"' not in dumped
