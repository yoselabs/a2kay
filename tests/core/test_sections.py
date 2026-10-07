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
    assert sections.lead(body) == "lead\n"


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
    assert all(sections.wire_len(sections.section(body, p.id) or "") <= 400 for p in parts)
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


def test_budgeted_view_of_a_long_sectioned_body_is_its_opening_plus_outline() -> None:
    body = "intro line\n" + "".join(f"\n## Part {k}\n\n{'w' * 300}\n" for k in range(10))
    view = sections.budgeted(body, budget=1000)
    assert view.truncated is True
    assert view.body.startswith("intro line\n\n## Part 0\n")  # the lead, then whole sections
    assert view.outline is not None
    first = int(view.outline[0].id.removeprefix("part-"))
    assert f"## Part {first - 1}\n" in view.body
    assert [s.id for s in view.outline] == [f"part-{k}" for k in range(first, 10)]


def test_budgeted_view_of_an_h1_first_body_descends_into_the_title() -> None:
    """The cold vault's 90K project is `# title` then 40 `##`: no lead before the first heading.

    The first heading's subtree is the whole document, so the outline is the `##` sections
    under it; the lead is the title, the first heading and its first paragraph, never a bare title.
    """
    body = "# Household move\n" + "".join(f"\n## Section {k}\n\n{'w' * 300}\n" for k in range(10))
    view = sections.budgeted(body, budget=1000)
    assert view.truncated is True
    assert view.body.startswith("# Household move\n\n## Section 0\n\n" + "w" * 300 + "\n")
    assert view.outline is not None
    assert view.outline[0].id.startswith("section-")
    assert all(s.level == 2 for s in view.outline)


def test_budgeted_view_of_a_long_heading_less_body_falls_back_to_line_parts() -> None:
    body = "\n\n".join("word " * 30 for _ in range(40)) + "\n"
    view = sections.budgeted(body, budget=1000)
    assert view.truncated is True
    assert view.outline is not None
    assert all(p.id.startswith("lines:") for p in view.outline)
    assert view.body.startswith("word ")
    assert sections.wire_len(view.body) + sum(sections.row_bytes(r) for r in view.outline) <= 1000
    assert view.body + "".join(sections.section(body, p.id) or "" for p in view.outline) == body


def test_budgeted_section_over_budget_recurses() -> None:
    body = "## Big\n\n" + "".join(f"### Sub {k}\n\n{'w' * 300}\n\n" for k in range(10)) + "## Small\n\nx\n"
    big = sections.section(body, "big")
    assert big is not None
    view = sections.budgeted(big, budget=1000)
    assert view.truncated is True
    assert view.body.startswith("## Big\n\n### Sub 0\n\nwww")
    assert view.outline is not None
    assert 0 < len(view.outline) < 10
    assert all(s.level == 3 for s in view.outline)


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
    part = sections.section(body, first.id)
    assert part is not None
    assert part.startswith(view.body)


# --- wire bytes, the lead, an outline that fits (read-fits-a-client) -------------------


def test_wire_len_is_the_bytes_inside_a_json_string() -> None:
    assert sections.wire_len("abc") == 3
    assert sections.wire_len("ж") == 2  # UTF-8, not escaped
    assert sections.wire_len('a\n"b"') == 8  # \n and each quote escape to two bytes


def test_the_lead_skips_a_separator_preamble() -> None:
    body = "---\n\n<!-- imported -->\n\n# Title\n\n## Scope\n\nWhat this is about.\n\n## Next\n\nmore\n"
    assert sections.lead(body) == "# Title\n\n## Scope\n\nWhat this is about.\n"


def test_the_lead_of_a_body_with_no_text_is_empty() -> None:
    assert sections.lead("---\n\n\n") == ""


def test_the_lead_takes_paragraphs_up_to_its_budget() -> None:
    para = "word " * 40  # 200 bytes
    body = "\n\n".join(para for _ in range(20)) + "\n"
    got = sections.lead(body, budget=700)
    assert got.count("word ") == 120  # three paragraphs; a fourth would pass 700
    assert body.startswith(got)


def test_the_lead_of_one_giant_table_is_cut_at_a_row() -> None:
    rows = "".join(f"| row {k} | {'cell ' * 20} |\n" for k in range(300))
    body = "| name | text |\n| --- | --- |\n" + rows
    got = sections.lead(body)
    assert got.startswith("| name | text |\n| --- | --- |\n| row 0 |")
    assert got.endswith("|\n")
    assert sections.wire_len(got) <= sections.LEAD_BYTES


def test_the_lead_of_one_long_line_is_cut_at_a_word() -> None:
    body = "word " * 2000
    got = sections.lead(body)
    assert got
    assert sections.wire_len(got) <= sections.LEAD_BYTES
    assert got.rstrip().endswith("word")


def test_a_preamble_longer_than_the_lead_is_listed_as_line_parts() -> None:
    preamble = "\n\n".join("intro " * 50 for _ in range(10)) + "\n"
    body = preamble + "".join(f"\n## Part {k}\n\n{'w' * 300}\n" for k in range(10))
    view = sections.budgeted(body, budget=1000, room=2500)  # the preamble alone is over the room
    assert view.outline is not None
    head = [r for r in view.outline if r.level == 0]
    assert head
    assert head[0].id.startswith("lines:1-")
    shown = "".join(sections.section(body, r.id) or "" for r in head)
    assert shown == body[: body.index("## Part 0")]
    assert [r.id for r in view.outline if r.level][:1] == ["part-0"]


def test_an_outline_over_its_room_folds_the_deepest_level() -> None:
    body = "".join(f"## Part {k}\n\n" + "".join(f"### Sub {k}.{j}\n\n{'w' * 100}\n\n" for j in range(10)) for k in range(10))
    tight = sections.budgeted(body, budget=1000, room=1500)
    assert tight.outline is not None
    assert {r.level for r in tight.outline} == {2}
    assert sum(sections.row_bytes(r) for r in tight.outline) + sections.wire_len(tight.body) <= 1500


def test_one_level_over_its_room_becomes_line_parts_of_the_whole_body() -> None:
    body = "".join(f"## A heading long enough to cost bytes {k}\n\n{'w' * 50}\n\n" for k in range(300))
    view = sections.budgeted(body, budget=1000, room=3000, part=5000)
    assert view.outline is not None
    assert all(r.level == 0 for r in view.outline)
    assert "".join(sections.section(body, r.id) or "" for r in view.outline) == body


def test_the_lead_skips_a_stray_yaml_block_at_the_top() -> None:
    body = "---\nkind: synthesis\nsource: k\n---\n\n# Title\n\nThe point.\n"
    assert sections.lead(body) == "# Title\n\nThe point.\n"


def test_a_leading_rule_over_prose_is_not_taken_for_yaml() -> None:
    body = "---\n\nPlain opening words.\n\n---\n\nmore\n"
    assert sections.lead(body).startswith("Plain opening words.")


def test_the_lead_shrinks_to_the_room_left() -> None:
    body = "\n\n".join("word " * 40 for _ in range(200)) + "\n"
    view = sections.budgeted(body, budget=100, room=500, part=5000)
    assert sections.wire_len(view.body) <= 500
    assert view.body


# --- a cut read fills its budget (reads-fill-the-budget) ------------------------------


def _big(n: int = 40, per: int = 1000) -> str:
    return "# Big\n" + "".join(f"\n## Part {k}\n\n{'word ' * (per // 5)}\n" for k in range(n))


def _covered(body: str, view: sections.View) -> str:
    """What the view's body and its outline ids give back, in order."""
    assert view.outline is not None
    return view.body + "".join(sections.section(body, row.id) or "" for row in view.outline)


def test_a_cut_body_shows_whole_leading_sections_up_to_the_budget() -> None:
    body = _big()
    view = sections.budgeted(body, budget=12_000)
    assert view.truncated is True
    assert view.outline is not None
    shown = [k for k in range(40) if f"## Part {k}\n" in view.body]
    assert shown == list(range(len(shown)))
    assert len(shown) >= 8, "the room is used, not left at a 1,500-byte lead"
    assert view.outline[0].id == f"part-{len(shown)}", "the outline lists what the body does not show"
    assert sections.wire_len(view.body) + sum(sections.row_bytes(r) for r in view.outline) <= 12_000


def test_what_a_filled_view_leaves_out_is_reachable_by_its_outline() -> None:
    body = _big()
    view = sections.budgeted(body, budget=12_000)
    assert _covered(body, view).strip() == body.strip()


def test_a_heading_less_body_fills_with_lines_and_outlines_the_rest() -> None:
    body = "\n\n".join(f"Turn {k}: " + "word " * 60 for k in range(200)) + "\n"
    view = sections.budgeted(body, budget=12_000)
    assert view.outline is not None
    assert sections.wire_len(view.body) > 8_000
    assert sections.wire_len(view.body) + sum(sections.row_bytes(r) for r in view.outline) <= 12_000
    assert all(r.id.startswith("lines:") for r in view.outline)
    assert view.body + "".join(sections.section(body, r.id) or "" for r in view.outline) == body


def test_a_body_under_one_big_heading_fills_with_its_lines() -> None:
    """A call is often `## Transcript` over everything: whole sections alone showed 850 bytes of 19 KB."""
    body = "Summary line.\n\n## Transcript\n\n" + "".join(f"[{k:02d}:00] me: " + "word " * 40 + "\n\n" for k in range(200))
    view = sections.budgeted(body, budget=12_000)
    assert view.outline is not None
    assert view.body.startswith("Summary line.\n\n## Transcript\n\n[00:00]")
    assert sections.wire_len(view.body) > 8_000
    assert sections.wire_len(view.body) + sum(sections.row_bytes(r) for r in view.outline) <= 12_000
    assert view.body + "".join(sections.section(body, r.id) or "" for r in view.outline) == body


# --- a line longer than a part (long-line-parts) -------------------------------------------

#: A raw machine transcript: one line of ~60K chars under a heading, the fact deep inside.
_RAW = "## Transcript\n\n" + "слово " * 6000 + "больше 20 штук " + "слово " * 4000 + "\n"


def _walk(body: str, id_: str) -> str:
    """Every part a reader reaches from ``id_`` by following outline ids it has not read."""
    seen: set[str] = set()
    read: list[str] = []
    todo = [id_]
    while todo:
        cur = todo.pop(0)
        if cur in seen:
            continue
        seen.add(cur)
        view = sections.budgeted_section(body, cur)
        assert view is not None, cur
        read.append(view.body)
        todo += [r.id for r in view.outline or []]
    return "".join(read)


def test_a_line_longer_than_a_part_is_read_to_its_end() -> None:
    assert "больше 20 штук" in _walk(_RAW, "transcript")


def test_each_part_of_a_long_line_comes_back_whole() -> None:
    view = sections.budgeted_section(_RAW, "lines:3-3")
    assert view is not None and view.outline
    for row in view.outline:
        part = sections.budgeted_section(_RAW, row.id)
        assert part is not None and not part.truncated, row.id
        assert sections.wire_len(part.body) <= sections.PART_BYTES


def test_parts_of_a_long_line_cover_it_at_word_breaks() -> None:
    line = _RAW.splitlines(keepends=True)[2]
    parts = sections.line_parts(line, sections.PART_BYTES, base_line=3)
    assert len(parts) > 1
    assert "".join(sections.section(_RAW, p.id) or "" for p in parts) == line
    assert all((sections.section(_RAW, p.id) or "").endswith((" ", "\n")) for p in parts)


def test_a_part_of_a_line_outside_the_line_is_none() -> None:
    assert sections.section("short\n", "lines:1:0-99") is None
