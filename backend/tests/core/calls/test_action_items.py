"""The Action items grammar and the line key (ADR 0075): what a line says, and what makes two lines one."""

from __future__ import annotations

import unicodedata

import pytest

from a2kay.core.calls.action_items import line_key, parse_section

_SECTION = "## Action items\n"


@pytest.mark.parametrize(
    ("line", "state", "owner", "text", "due"),
    [
        ("- [ ] (me) Send the tide report", "open", "me", "Send the tide report", None),
        ("- [x] (me) Send the tide report", "done", "me", "Send the tide report", None),
        ("- [X] (me) Send the tide report", "done", "me", "Send the tide report", None),
        ("- [ ] (others) Hand over the buoys", "open", "others", "Hand over the buoys", None),
        ("- [ ] (others — Robin Vale) Book the pilot boat", "open", "others — Robin Vale", "Book the pilot boat", None),
        ("- [ ] (others - Acme) Name a contact", "open", "others - Acme", "Name a contact", None),
        ("- [ ] (others — Acme (Ana/Mira)) Send the deck", "open", "others — Acme (Ana/Mira)", "Send the deck", None),
        ("- [ ] (me + Robin) Brainstorm uses", "open", "me + Robin", "Brainstorm uses", None),
        ("- [ ] (me) Send the report 📅 2026-11-12", "open", "me", "Send the report", "2026-11-12"),
        ("* [ ] (me) Star bullet", "open", "me", "Star bullet", None),
        ("  - [ ] (me) Indented", "open", "me", "Indented", None),
    ],
)
def test_a_conforming_line_reads_as_state_owner_text_and_due(line: str, state: str, owner: str, text: str, due: str | None) -> None:
    parsed = parse_section(_SECTION + line + "\n")
    assert parsed.unparsed == []
    assert [(i.state, i.owner, i.text, i.due) for i in parsed.items] == [(state, owner, text, due)]
    assert parsed.items[0].quote == line.strip()


@pytest.mark.parametrize(
    "line",
    [
        "- Dario: bullet list of insights",
        "- [ ] Send the tide report",  # no owner
        "- [] (me) no space in the box",
        "- [ ] () empty owner",
        "- [ ] (me)",  # no text
        "- [ ] (me) bad date 📅 tomorrow",
        "1. [ ] (me) numbered",
        "Some prose under the heading",
    ],
)
def test_a_line_outside_the_grammar_is_unparsed_not_dropped(line: str) -> None:
    parsed = parse_section(_SECTION + line + "\n")
    assert parsed.items == []
    assert [u.strip() for u in parsed.unparsed] == [line.strip()]


@pytest.mark.parametrize("body", ["_(none)_", "None.", "none", "None"])
def test_an_explicit_none_is_an_empty_section_not_an_unparsed_one(body: str) -> None:
    parsed = parse_section(f"{_SECTION}\n{body}\n")
    assert (parsed.items, parsed.unparsed, parsed.none) == ([], [], True)


def test_blank_lines_and_the_heading_are_not_lines() -> None:
    parsed = parse_section("## Action items\n\n- [ ] (me) One\n\n- [x] (me) Two\n\n")
    assert [i.text for i in parsed.items] == ["One", "Two"]
    assert parsed.unparsed == []


_SAME = [
    ("- [ ] (me) Send the tide report", "- [x] (me) Send the tide report"),  # state is a signal, not identity
    ("- [ ] (me) Send the tide report", "- [ ] (others — Robin) Send the tide report"),  # owner relabel
    ("- [ ] (me) Send the tide report", "- [ ] (me) Send the tide report 📅 2026-11-12"),  # a date added
    ("- [ ] (me) Send the tide report", "- [ ] (me)   send  THE tide   report  "),  # case and whitespace
    ("- [ ] (me) Send the tide report", "- [ ] (me) Send the tide report."),  # trailing punctuation
    ("- [ ] (me) Café opening", "- [ ] (me) " + unicodedata.normalize("NFD", "Café opening")),  # NFC
]


@pytest.mark.parametrize(("a", "b"), _SAME)
def test_lines_that_differ_only_in_state_owner_date_case_space_or_punctuation_share_a_key(a: str, b: str) -> None:
    first, second = (parse_section(_SECTION + x + "\n").items[0] for x in (a, b))
    assert first.key == second.key


@pytest.mark.parametrize(
    ("a", "b"),
    [
        ("- [ ] (me) Send the tide report", "- [ ] (me) Send the tide reports"),
        ("- [ ] (me) Send the tide report", "- [ ] (me) Chase the tide report"),
    ],
)
def test_a_changed_word_is_a_new_line(a: str, b: str) -> None:
    first, second = (parse_section(_SECTION + x + "\n").items[0] for x in (a, b))
    assert first.key != second.key


def test_the_key_is_a_short_stable_hex_digest_of_the_text() -> None:
    assert line_key("Send the tide report") == line_key("  send the TIDE report.")
    key = line_key("Send the tide report")
    assert len(key) == 12
    assert all(c in "0123456789abcdef" for c in key)
