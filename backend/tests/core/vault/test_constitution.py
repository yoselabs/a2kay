"""Tests for the ingestion-constitution parser (ingestion-constitution)."""

from __future__ import annotations

from typing import TYPE_CHECKING

from a2kay.core.vault.constitution import GLOBAL_SCOPE, parse, read

if TYPE_CHECKING:
    from pathlib import Path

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


def test_comment_only_section_is_treated_as_empty() -> None:
    """A placeholder section (only an HTML comment) does not count as a real rule."""
    c = parse("## global\n\n<!-- seeded empty, add rules here -->\n\n## statements\n\n- a real rule.\n")
    assert c.global_body is None  # comment-only global → no global rules yet
    assert "statements" in c.sections  # a section with real prose survives
    # A vault whose ONLY content is placeholder comments parses to empty.
    assert parse("## global\n\n<!-- nothing yet -->\n").is_empty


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


def test_a_comment_beside_a_rule_is_not_part_of_it() -> None:
    """An HTML comment is a note to the file's author: a section keeps its rule and drops the note (ADR 0053)."""
    c = parse("## global\n\nName the berth first.\n\n<!-- for the author: keep this short -->\n")
    assert c.global_body == "Name the berth first."


def test_a_heading_naming_several_fields_scopes_one_rule_to_each_and_delivers_it_once() -> None:
    c = parse("## doc_type, source_type\n\nOne rule for two kinds.\n\n## strength\n\nrule B\n")
    assert c.sections["doc_type"] == c.sections["source_type"] == "One rule for two kinds."
    assert c.scoped_to({"doc_type", "source_type", "strength"}) == ["One rule for two kinds.", "rule B"]


def test_then_drops_a_rule_the_vault_repeats_from_the_plugins() -> None:
    """a2kay-ba8o.50: a vault file that copies a kernel rule must not send it twice."""
    plugin = parse("## strength\n\n- **Decompose only on reference.** One piece.\n- **Strength describes the evidence.** A ladder.\n")
    vault = parse("## strength\n\n- **Strength describes the evidence.** A ladder.\n- Own rule.\n\n## global\n\nOwn global.\n")
    both = plugin.then(vault)
    assert both.sections["strength"].count("Strength describes the evidence") == 1
    assert both.sections["strength"].endswith("- Own rule.")
    assert both.global_body == "Own global."
    assert plugin.then(plugin).sections == plugin.sections
