"""The Action items step of ``a2kay migrate`` (``a2kay_migrations/action_items.py``, ADR 0075, vault format 8).

A conversation's Action items section is brought into the grammar the write rule enforces, so no
item is lost to a refusal and none is dropped by the migration: every line becomes an item, and
a guess (an owner not named, a line that was prose) is flagged for the owner.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from a2kay.app import init_vault
from a2kay.core.action_items import parse_section
from a2kay_migrations.action_items import migrate_action_items, normalise_line

if TYPE_CHECKING:
    from pathlib import Path

    from a2kay.core.layout import VaultLayout

_NOTE = "Conversations/2026/10/2026-10-06_10-00-00Z.md"


@pytest.mark.parametrize(
    ("line", "expected", "flag"),
    [
        # already in the grammar: untouched, not flagged
        ("- [ ] (me) Send the tide report", "- [ ] (me) Send the tide report", None),
        ("- [x] (others — Ana Ortiz) Book the boat 📅 2026-11-02", "- [x] (others — Ana Ortiz) Book the boat 📅 2026-11-02", None),
        ("", "", None),
        ("_(none)_", "_(none)_", None),
        # a box with no owner
        ("- [ ] Send the tide report", "- [ ] (others) Send the tide report", "owner not named"),
        ("- [x] Send the tide report", "- [x] (others) Send the tide report", "owner not named"),
        ("- [] Send the tide report", "- [ ] (others) Send the tide report", "owner not named"),
        # a plain bullet, a star, a number
        ("- Send the tide report", "- [ ] (others) Send the tide report", "owner not named"),
        ("* Send the tide report", "- [ ] (others) Send the tide report", "owner not named"),
        ("1. Send the tide report", "- [ ] (others) Send the tide report", "owner not named"),
        ("  - Send the tide report", "- [ ] (others) Send the tide report", "owner not named"),
        # a name before a colon is the owner, still to be checked (it may be the vault's owner)
        ("- Ana Ortiz: send the tide report", "- [ ] (others — Ana Ortiz) send the tide report", "owner taken from the sentence"),
        (
            "- Doron: bullet list of insights. Denis: progress slide",
            "- [ ] (others — Doron) bullet list of insights. Denis: progress slide",
            "owner taken from the sentence",
        ),
        # prose is kept as an item, flagged
        ("Send the tide report on Friday", "- [ ] (others) Send the tide report on Friday", "was prose"),
        # a date that is no date loses the emoji, keeps the words
        ("- [ ] (me) Send it 📅 tomorrow", "- [ ] (me) Send it (due: tomorrow)", "date was not a date"),
        ("- [ ] (me) Send it 📅", "- [ ] (me) Send it", "date was not a date"),
        # none, said in other ways
        ("None.", "_(none)_", None),
        ("none", "_(none)_", None),
        ("- None", "_(none)_", None),
        ("- (none)", "_(none)_", None),
    ],
)
def test_a_line_becomes_an_item_and_a_guess_is_flagged(line: str, expected: str, flag: str | None) -> None:
    assert normalise_line(line) == (expected, flag)


@pytest.mark.parametrize(
    "line", ["- [ ] (me) Send the tide report", "- [x] (others) Done", "- [ ] (me + Ana) Plan 📅 2026-12-01", "_(none)_"]
)
def test_a_normalised_line_is_a_fixed_point(line: str) -> None:
    once, _ = normalise_line(line)
    assert normalise_line(once) == (once, None)


def _vault(tmp_path: Path) -> VaultLayout:
    return init_vault("kay-test", vault_root=tmp_path / "vault", config_root=tmp_path / "config")


def _put(layout: VaultLayout, rel: str, text: str) -> None:
    path = layout.vault_root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _read(layout: VaultLayout, rel: str) -> str:
    return (layout.vault_root / rel).read_text(encoding="utf-8")


def _run(layout: VaultLayout) -> list[str]:
    said: list[str] = []
    migrate_action_items(layout, said.append)
    return said


_LEGACY = (
    "---\ntype: conversation\ntitle: Harbor weekly\nstarted_at: '2026-10-06T10:00:00Z'\n---\n"
    "## Summary\nShip on Friday.\n\n"
    "## Action items\n\n- [ ] (me) Send the tide report\n- Ana Ortiz: book the pilot boat\n- Chase the buoys\n\n"
    "## Key facts\n- Not an action item\n"
)


def test_the_section_is_rewritten_in_place_and_nothing_else_moves(tmp_path: Path) -> None:
    layout = _vault(tmp_path)
    _put(layout, _NOTE, _LEGACY)
    said = _run(layout)
    text = _read(layout, _NOTE)
    assert "- [ ] (me) Send the tide report\n- [ ] (others — Ana Ortiz) book the pilot boat\n- [ ] (others) Chase the buoys\n" in text
    assert text.startswith("---\ntype: conversation\ntitle: Harbor weekly\n")
    assert "## Key facts\n- Not an action item\n" in text
    assert "## Summary\nShip on Friday.\n" in text
    assert any("2 line(s)" in sentence and "1 conversation" in sentence for sentence in said)


def test_the_ledger_names_each_conversation_and_line_that_needs_the_owner_to_look(tmp_path: Path) -> None:
    layout = _vault(tmp_path)
    _put(layout, _NOTE, _LEGACY)
    said = _run(layout)
    ledger = "\n".join(said)
    assert "conversation/2026-10-06_10-00-00Z" in ledger
    assert "owner taken from the sentence" in ledger
    assert "book the pilot boat" in ledger
    assert "owner not named" in ledger
    assert "Chase the buoys" in ledger


def test_a_second_run_changes_nothing_and_says_nothing(tmp_path: Path) -> None:
    layout = _vault(tmp_path)
    _put(layout, _NOTE, _LEGACY)
    _run(layout)
    first = _read(layout, _NOTE)
    assert _run(layout) == []
    assert _read(layout, _NOTE) == first


def test_after_the_step_the_section_parses_with_nothing_unparsed(tmp_path: Path) -> None:
    layout = _vault(tmp_path)
    _put(layout, _NOTE, _LEGACY)
    _run(layout)
    body = _read(layout, _NOTE)
    section = body[body.index("## Action items") : body.index("## Key facts")]
    parsed = parse_section(section)
    assert parsed.unparsed == []
    assert len(parsed.items) == 3


def test_a_conversation_without_the_section_and_a_section_with_none_are_left_alone(tmp_path: Path) -> None:
    layout = _vault(tmp_path)
    plain = "---\ntype: conversation\ntitle: A\nstarted_at: '2026-10-07T10:00:00Z'\n---\n## Summary\nNo section.\n"
    none = "---\ntype: conversation\ntitle: B\nstarted_at: '2026-10-08T10:00:00Z'\n---\n## Action items\n_(none)_\n"
    _put(layout, "Conversations/2026/10/2026-10-07_10-00-00Z.md", plain)
    _put(layout, "Conversations/2026/10/2026-10-08_10-00-00Z.md", none)
    assert _run(layout) == []
    assert _read(layout, "Conversations/2026/10/2026-10-07_10-00-00Z.md") == plain
    assert _read(layout, "Conversations/2026/10/2026-10-08_10-00-00Z.md") == none


def test_a_heading_that_is_not_action_items_is_not_touched(tmp_path: Path) -> None:
    layout = _vault(tmp_path)
    head = "---\ntype: conversation\ntitle: C\nstarted_at: '2026-10-09T10:00:00Z'\n---\n"
    text = head + "## Action items — none formally agreed\n- Followed up later\n"
    _put(layout, "Conversations/2026/10/2026-10-09_10-00-00Z.md", text)
    assert _run(layout) == []
    assert _read(layout, "Conversations/2026/10/2026-10-09_10-00-00Z.md") == text


def test_a_name_the_owner_gave_is_me_and_not_flagged(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    assert normalise_line("- Ana Ortiz: send it", frozenset({"ana ortiz"})) == ("- [ ] (me) send it", None)
    monkeypatch.setenv("A2KAY_MIGRATE_OWNER_NAMES", "Ana Ortiz, Ana")
    layout = _vault(tmp_path)
    _put(layout, _NOTE, _LEGACY)
    said = _run(layout)
    assert "- [ ] (me) book the pilot boat" in _read(layout, _NOTE)
    assert not any("owner taken from the sentence" in sentence for sentence in said)


@pytest.mark.parametrize(
    "line",
    [
        "- [ ] (a) ",
        "- (a)",
        "- [ ] (bob)",
        "- [x]",
        "- 📅",
        "- [ ] 📅 2026-11-12",
        "- (me) 📅 2026-11-12",
        "- Bob: 📅 2026-01-01",
        "| who | what |",
        "|---|---|",
        "> quote",
        "<!-- c -->",
        "---",
    ],
)
def test_whatever_a_line_is_the_result_parses_as_one_item(line: str) -> None:
    new, _ = normalise_line(line)
    parsed = parse_section(new)
    assert (len(parsed.items), parsed.unparsed) == (1, [])


def test_a_code_block_in_the_section_is_neither_item_nor_unparsed() -> None:
    parsed = parse_section("## Action items\n- [ ] (me) a\n```\ncode\n```\n")
    assert (len(parsed.items), parsed.unparsed) == (1, [])
