"""The Action items step of ``a2kay migrate`` (``a2kay_migrations/recordings/action_items.py``, ADR 0075, vault format 8).

A conversation's Action items section is brought into the grammar the write rule enforces, so no
item is lost to a refusal and none is dropped by the migration: every line becomes an item, and
a guess (an owner not named, a line that was prose) is flagged for the owner.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from a2kay.app import init_vault
from a2kay.core.calls.action_items import parse_section
from a2kay_migrations.owner_names import Owner, load_owner
from a2kay_migrations.recordings.action_items import migrate_action_items, normalise_line

if TYPE_CHECKING:
    from pathlib import Path

    from a2kay.core.vault.layout import VaultLayout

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
            "- Dario: bullet list of insights. Quinn: progress slide",
            "- [ ] (others — Dario) bullet list of insights.\n- [ ] (others — Quinn) progress slide",
            "split into 2 items; owner taken from the sentence; owner taken from the sentence",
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


_OWNER = Owner(names=(("robin", "vale"), ("robin",)), rivals=frozenset({"mira"}))
_AMBIGUOUS = Owner(names=(("robin", "vale"),), rivals=frozenset({"robin"}))


@pytest.mark.parametrize(
    ("line", "expected", "flag"),
    [
        # the owner's names: whole, initials, a slash list, a trailing date
        ("- Robin: send it", "- [ ] (me) send it", None),
        ("- Robin V.: send it", "- [ ] (me) send it", None),
        ("- Robin Vale: send it", "- [ ] (me) send it", None),
        ("- Robin/Mira: hand it over", "- [ ] (me + Mira) hand it over", None),
        ("- Robin / Ilya / Mira: find the study", "- [ ] (me + Ilya + Mira) find the study", None),
        ("- Mira / Ilya: find the study", "- [ ] (others — Mira + Ilya) find the study", "owner taken from the sentence"),
        ("- Robin, 2026-10-19 evening: clean the deck", "- [ ] (me) clean the deck (2026-10-19 evening)", None),
        # a word that is no person
        ("- Open: whether to meet before the call", "- [ ] (others) Open: whether to meet before the call", "owner not named"),
        ("- Everyone: add inputs", "- [ ] (others) Everyone: add inputs", "owner not named"),
        # another person's name is never me; the owner named in the text stays out of the label
        ("- Mira: artefacts from Robin", "- [ ] (others — Mira) artefacts from Robin", "owner taken from the sentence"),
        ("- Ilya: send it (asked by Robin)", "- [ ] (others — Ilya) send it (asked by Robin)", "owner taken from the sentence"),
        # two Name: parts are two items
        (
            "- Mira: bullet list of insights. Robin: progress slide, milestones slide",
            "- [ ] (others — Mira) bullet list of insights.\n- [ ] (me) progress slide, milestones slide",
            "split into 2 items; owner taken from the sentence",
        ),
        # nested parentheses in an owner are in the grammar
        ("- [ ] (others — Acme (Ana/Mira)) Send the deck", "- [ ] (others — Acme (Ana/Mira)) Send the deck", None),
    ],
)
def test_the_owner_is_read_from_the_label_by_the_owners_names(line: str, expected: str, flag: str | None) -> None:
    assert normalise_line(line, _OWNER) == (expected, flag)


def test_a_first_name_another_person_shares_is_reported_and_not_guessed() -> None:
    assert normalise_line("- Robin: send it", _AMBIGUOUS) == (
        "- [ ] (others — Robin) send it",
        "name could be the owner or another person",
    )
    assert normalise_line("- Robin Vale: send it", _AMBIGUOUS) == ("- [ ] (me) send it", None)


def test_an_unowned_item_takes_the_speaker_label_above_it() -> None:
    assert normalise_line("- send the deck", _OWNER, "Robin") == ("- [ ] (me) send the deck", "owner from the speaker label above")


_METADATA = (
    "---\ntype: conversation\ntitle: M\nstarted_at: '2026-10-10T10:00:00Z'\n---\n"
    "## Summary\nS.\n\n## Action items\n\nended_at estimated: no times.\n---\n> Source: a transcript.\n"
    "**Robin:**\n- send the deck\n- [ ] (others) Chase\n"
)


def test_metadata_and_a_speaker_label_leave_the_section_and_the_label_owns_the_items_under_it(tmp_path: Path) -> None:
    layout = _vault(tmp_path)
    _put(layout, _NOTE, _METADATA)
    _put(layout, "Profile/me.md", "---\ntitle: Robin Vale\naliases: [Robin]\n---\nMe.\n")
    said = _run(layout)
    text = _read(layout, _NOTE)
    section = text[text.index("## Action items") :]
    assert "ended_at estimated: no times." in text[: text.index("## Action items")]
    assert "**Robin:**" in text[: text.index("## Action items")]
    assert "---\n> Source: a transcript." in text[: text.index("## Action items")]
    assert parse_section(section).unparsed == []
    assert [i.owner for i in parse_section(section).items] == ["me", "others"]
    assert any("moved above the section" in sentence for sentence in said)
    assert _run(layout) == []


def test_the_owners_names_come_from_the_profile_and_another_persons_first_name_is_a_rival(tmp_path: Path) -> None:
    layout = _vault(tmp_path)
    _put(layout, "Profile/me.md", "---\ntitle: Robin Vale\naliases: [Rob V.]\n---\nMe.\n")
    _put(layout, "People/robin-quill/README.md", "---\ntype: person\ntitle: Robin Quill\n---\n")
    owner = load_owner(layout)
    assert owner.judge("Rob V.") == "me"
    assert owner.judge("Robin Vale") == "me"
    assert owner.judge("Robin") == "unsure"
    assert owner.judge("Robin Quill") == "other"


def test_the_environment_overrides_the_profile(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    layout = _vault(tmp_path)
    _put(layout, "Profile/me.md", "---\ntitle: Robin Vale\n---\n")
    monkeypatch.setenv("A2KAY_MIGRATE_OWNER_NAMES", "Mira Okoye, Mira")
    owner = load_owner(layout)
    assert (owner.judge("Mira"), owner.judge("Robin Vale")) == ("me", "other")


def test_the_aliases_of_the_owners_own_person_are_the_owners_and_beat_a_rival_first_name(tmp_path: Path) -> None:
    layout = _vault(tmp_path)
    _put(layout, "Profile/me.md", "---\ntitle: Robin Vale\n---\nMe.\n")
    _put(layout, "People/robin-vale/README.md", "---\ntype: person\ntitle: Robin Vale\naliases: [Robin, RV]\n---\n")
    _put(layout, "People/robin-quill/README.md", "---\ntype: person\ntitle: Robin Quill\n---\n")
    owner = load_owner(layout)
    assert [owner.judge(n) for n in ("Robin", "RV", "Robin Quill")] == ["me", "me", "other"]


def test_a_target_note_under_a_speaker_label_is_no_item_and_leaves_the_section(tmp_path: Path) -> None:
    layout = _vault(tmp_path)
    _put(layout, _NOTE, _call("", "**Robin:**\n- send the deck\n- Target: ready by Friday"))
    _run(layout)
    text = _read(layout, _NOTE)
    assert text.index("Target: ready") < text.index("## Action items")
    assert [i.text for i in parse_section(text[text.index("## Action items") :]).items] == ["send the deck"]


# --- a bare first name is settled by who took part -------------------------------------------------------------------


def _people_vault(tmp_path: Path) -> VaultLayout:
    layout = _vault(tmp_path)
    _put(layout, "Profile/me.md", "---\ntitle: Robin Vale\n---\nMe.\n")
    _put(layout, "People/robin-vale/README.md", "---\ntype: person\ntitle: Robin Vale\naliases: [Robin]\n---\n")
    _put(layout, "People/robin-quill/README.md", "---\ntype: person\ntitle: Robin Quill\n---\n")
    _put(layout, "People/mira-okoye/README.md", "---\ntype: person\ntitle: Mira Okoye\n---\n")
    return layout


def _call(extra: str, items: str) -> str:
    return f"---\ntype: conversation\ntitle: T\nstarted_at: '2026-10-06T10:00:00Z'\n{extra}---\n## Action items\n{items}\n"


@pytest.mark.parametrize(
    ("extra", "line", "owner", "flag", "tier"),
    [
        # the only participant it fits is the owner: me, sure
        ("participants: [Robin Vale, Mira Okoye]\n", "- Robin: send it", "me", None, "high"),
        # a person in the people edge counts too, with or without a participant name
        ("people: ['[[person/robin-vale|Robin Vale]]']\n", "- Robin: send it", "me", None, "high"),
        # the only one is someone else: named, flagged
        (
            "participants: [Robin Vale, Mira Okoye]\n",
            "- Mira: send it",
            "others — Mira Okoye",
            None,
            "medium",
        ),
        # a silent attendee is a participant
        (
            "participants: [Mira Okoye]\npeople: ['[[person/robin-quill|Robin Quill]]']\n",
            "- Robin: send it",
            "others — Robin Quill",
            "could be the owner assigned in absence",
            "medium",
        ),
        # the owner is an alias of the name and nobody at the table fits: assumed me, low
        ("participants: [Mira Okoye]\n", "- Robin: send it", "me", "assumed: not a participant", "low"),
        ("", "- Robin: send it", "me", "assumed: not a participant", "low"),
    ],
)
def test_a_bare_first_name_is_settled_by_the_participants(
    tmp_path: Path, *, extra: str, line: str, owner: str, flag: str | None, tier: str
) -> None:
    layout = _people_vault(tmp_path)
    _put(layout, _NOTE, _call(extra, line))
    said = _run(layout)
    parsed = parse_section(_read(layout, _NOTE))
    assert [i.owner for i in parsed.items] == [owner]
    ledger = "\n".join(said)
    assert (flag in ledger) if flag else ("could be the owner" not in ledger and "assumed" not in ledger)
    assert f"1 {tier}" in ledger


def test_a_name_that_fits_the_owner_and_another_participant_is_asked_not_guessed(tmp_path: Path) -> None:
    layout = _people_vault(tmp_path)
    _put(layout, _NOTE, _call("participants: [Robin Vale, Robin Quill]\n", "- Robin: send it"))
    said = _run(layout)
    assert "- [ ] (others — Robin, unresolved) send it" in _read(layout, _NOTE)
    assert any("1 unresolved" in sentence and "1 ask(s)" in sentence for sentence in said)
    asks = sorted((layout.vault_root / "Asks").glob("*.md"))
    assert len(asks) == 1
    text = asks[0].read_text(encoding="utf-8")
    assert "asked_by: migrate" in text
    assert "- Robin Vale" in text
    assert "- Robin Quill" in text
    assert "[[conversation/2026-10-06_10-00-00Z]]" in text
    assert "send it" in text
    assert _run(layout) == []
    assert len(sorted((layout.vault_root / "Asks").glob("*.md"))) == 1


def test_a_guessed_line_in_the_ledger_shows_what_it_became_and_what_to_judge_it_by(tmp_path: Path) -> None:
    layout = _people_vault(tmp_path)
    _put(layout, _NOTE, _call("participants: [Robin Vale, Robin Quill, Mira Okoye]\n", "- Robin: no more requests"))
    other = "Conversations/2026/10/2026-10-07_10-00-00Z.md"
    _put(layout, other, _call("participants: [Mira Okoye]\n", "- Robin: send it"))
    ledger = "\n".join(_run(layout))
    assert "`- Robin: no more requests` -> (others — Robin, unresolved) [candidates: Robin Vale, Robin Quill]" in ledger
    assert "`- Robin: send it` -> (me) [participants: Mira Okoye]" in ledger


def test_the_whole_ledger_lists_every_bare_name_decision_the_flagged_ones_leave_out(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    layout = _people_vault(tmp_path)
    _put(layout, _NOTE, _call("participants: [Robin Vale, Mira Okoye]\n", "- Robin/Mira: hand over\n- Mira: send it"))
    assert not any(sentence.startswith("conversation/") for sentence in _run(layout))
    _put(layout, _NOTE, _call("participants: [Robin Vale, Mira Okoye]\n", "- Robin/Mira: hand over\n- Mira: send it"))
    monkeypatch.setenv("A2KAY_MIGRATE_LEDGER", "all")
    ledger = "\n".join(_run(layout))
    assert "Robin high, Mira medium: `- Robin/Mira: hand over` -> (me + Mira Okoye)" in ledger
    assert "Mira medium: `- Mira: send it` -> (others — Mira Okoye)" in ledger
