"""The body splitter a budgeted read stands on (05-read-granularity §4.1)."""

from __future__ import annotations

import pytest

from a2kay.core import sections


def _ids(body: str) -> list[str]:
    return [s.id for s in sections.outline(body)]


def test_slugs_are_github_style_and_deduped_in_document_order() -> None:
    body = "# Plan\n\n## Scope & Goals\n\nx\n\n## Scope & Goals\n\ny\n\n### Ничего страшного 🚀\n\nz\n"
    assert _ids(body) == ["plan", "scope--goals", "scope--goals-2", "ничего-страшного-"]


def test_a_section_is_its_heading_and_subtree_to_the_next_peer() -> None:
    body = "lead\n\n## A\n\na1\n\n### A.1\n\na2\n\n## B\n\nb\n"
    assert sections.section(body, "a") == "## A\n\na1\n\n### A.1\n\na2\n\n"
    assert sections.section(body, "a1") == "### A.1\n\na2\n\n"
    assert sections.section(body, "b") == "## B\n\nb\n"
    assert sections.lead(body) == "lead\n\n"


def test_outline_reports_level_and_chars() -> None:
    body = "## A\n\naaaa\n\n## B\n\nb\n"
    rows = sections.outline(body)
    assert [(s.heading, s.level, s.chars) for s in rows] == [("A", 2, len("## A\n\naaaa\n\n")), ("B", 2, len("## B\n\nb\n"))]


def test_unknown_id_is_none() -> None:
    assert sections.section("## A\n\nx\n", "nope") is None


def test_heading_less_body_splits_into_line_parts_at_blank_lines() -> None:
    para = "word " * 30  # 150 chars a paragraph
    body = "\n\n".join(para for _ in range(20)) + "\n"
    parts = sections.line_parts(body, budget=400)
    assert len(parts) > 1
    assert all(p.id.startswith("lines:") for p in parts)
    assert all(p.chars <= 400 for p in parts)
    # every part ends at a paragraph boundary, and together they are the body
    assert "".join(sections.section(body, p.id) or "" for p in parts) == body


def test_lines_id_round_trips_any_range() -> None:
    body = "one\ntwo\nthree\nfour\n"
    assert sections.section(body, "lines:2-3") == "two\nthree\n"
    assert sections.section(body, "lines:3-9") is None  # past the end is not a section
    assert sections.section(body, "lines:0-1") is None


@pytest.mark.parametrize("bad", ["lines:", "lines:a-b", "lines:3-2"])
def test_malformed_lines_id_is_none(bad: str) -> None:
    assert sections.section("a\nb\nc\n", bad) is None


def test_budgeted_view_of_a_short_body_is_the_whole_body() -> None:
    view = sections.budgeted("## A\n\nshort\n", budget=100)
    assert view.body == "## A\n\nshort\n"
    assert view.outline is None
    assert view.truncated is False


def test_budgeted_view_of_a_long_sectioned_body_is_lead_plus_outline() -> None:
    body = "intro line\n" + "".join(f"\n## Part {k}\n\n{'w' * 300}\n" for k in range(10))
    view = sections.budgeted(body, budget=1000)
    assert view.truncated is True
    assert view.body == "intro line\n\n"
    assert view.outline is not None
    assert [s.id for s in view.outline] == [f"part-{k}" for k in range(10)]


def test_budgeted_view_of_an_h1_first_body_descends_into_the_title() -> None:
    """The cold vault's 90K project is `# title` then 40 `##`: no lead before the first heading.

    The first heading's subtree is the whole document, so the view recurses into it: the
    body is the title line, the outline is the `##` sections under it.
    """
    body = "# Household move\n" + "".join(f"\n## Section {k}\n\n{'w' * 300}\n" for k in range(10))
    view = sections.budgeted(body, budget=1000)
    assert view.truncated is True
    assert view.body == "# Household move\n\n"
    assert view.outline is not None
    assert view.outline[0].id == "section-0"
    assert all(s.level == 2 for s in view.outline)


def test_budgeted_view_of_a_long_heading_less_body_falls_back_to_line_parts() -> None:
    body = "\n\n".join("word " * 30 for _ in range(40)) + "\n"
    view = sections.budgeted(body, budget=1000)
    assert view.truncated is True
    assert view.outline is not None
    assert view.outline[0].id.startswith("lines:1-")
    assert view.body == sections.section(body, view.outline[0].id)


def test_budgeted_section_over_budget_recurses() -> None:
    body = "## Big\n\n" + "".join(f"### Sub {k}\n\n{'w' * 300}\n\n" for k in range(10)) + "## Small\n\nx\n"
    big = sections.section(body, "big")
    assert big is not None
    view = sections.budgeted(big, budget=1000)
    assert view.truncated is True
    assert view.body == "## Big\n\n"
    assert view.outline is not None
    assert [s.level for s in view.outline] == [3] * 10


def test_line_part_ids_are_absolute_in_the_whole_body() -> None:
    """A part of a section names lines of the entity's body, so `section=` can fetch it."""
    filler = "\n\n".join("word " * 30 for _ in range(30))
    body = "## Head\n\nshort\n\n## Call\n\n" + filler + "\n"
    call = sections.section(body, "call")
    assert call is not None
    offset = body.index(call)
    view = sections.budgeted(call, budget=1000, base_line=body[:offset].count("\n") + 1)
    assert view.outline is not None
    first = view.outline[0]
    assert first.id.startswith("lines:5-")
    assert sections.section(body, first.id) == view.body
