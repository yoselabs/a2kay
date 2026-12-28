"""Content rules of ADR 0055 (``services/content_checks.py``): a title that leans on its context, and two
entities of a ``novelty`` kind that say one thing. The write path is the scenarios of
``tests/usecases/entities/log_an_observation.feature``; these pin the rules' edges."""

from __future__ import annotations

from typing import TYPE_CHECKING, override

import pytest

from a2kay.core.entity import Entity
from a2kay.core.schema import EntityType, FieldSpec, IdSpec, NoveltySpec
from a2kay.services.content_checks import EntityNames, entity_findings, local_paths, near_duplicates, plain_quotes, title_overlap
from a2kay.services.excerpts import RecordText
from a2kay.services.validation import ValidationService

if TYPE_CHECKING:
    from pathlib import Path

_KIND = EntityType(
    id=IdSpec(type="slug"),
    name="remark",
    file_pattern="Remarks/{slug}.md",
    shape="leaf",
    novelty=NoveltySpec(speaker="said_by", seen="last_seen"),
    fields=(
        FieldSpec(name="title", type="string", required=True, standalone=True),
        FieldSpec(name="said_by", type="set[link[person]]"),
        FieldSpec(name="restates", type="set[link[remark]]"),
    ),
)


def _remark(id_: str, title: str, *speakers: str, **more: object) -> Entity:
    return Entity(type="remark", id=id_, fields={"title": title, "said_by": [f"[[person/{s}]]" for s in speakers], **more})


@pytest.mark.parametrize(
    ("title", "words"),
    [
        ("Robin: they moved the dredging", ["they"]),
        ("The crane arrives tomorrow, not next week", ["next week", "tomorrow"]),
        ("Robin: the crane arrives on 2026-10-21", []),
        ("Thereafter the berth opened", []),
        ("Gates that decide continue or stop", []),
        ("The ruling that they appealed", ["they"]),
        ("Robin: that meeting moved to this call", ["that meeting", "this call"]),
        ("The crane is here today", ["here", "today"]),
        ("Robin: that is the crane", []),
        ("Everything that matters is this", []),
        ('Robin says "maybe I am blind but they are gone"', []),
        ("Robin says \u201cthey are gone here\u201d", []),
        ("Robin says \u2018they are gone\u2019", []),
        ('Robin says "they are gone" and they left tomorrow', ["they", "tomorrow"]),
        ('Robin says "they are gone', ["they"]),
        ("It isn't clear they left", ["they"]),
    ],
)
def test_a_standalone_title_is_warned_for_each_word_that_leans_on_its_context(title: str, words: list[str]) -> None:
    found = [f for f in entity_findings(_remark("r", title), _KIND, {"remark": _KIND}, None) if f.check == "unresolved_deictic"]
    assert [f.facts for f in found] == ([{"words": words}] if words else [])


def test_title_overlap_counts_shared_words_case_and_padding_aside() -> None:
    assert title_overlap("Gauge 3 reads 40 cm high", "gauge 03 reads 40 CM high") == 1.0
    assert title_overlap("Gauge 3 reads high", "Crane stalled") == 0.0
    assert title_overlap("", "anything") == 0.0


def test_a_leading_date_is_no_likeness_between_titles() -> None:
    assert title_overlap("2026-10-14: pump three failed", "2026-10-21: lamp flickered nightly") == 0.0
    assert title_overlap("2026-10-14: pump three failed", "2026-10-21: Pump three failed") == 1.0
    assert title_overlap("2026-10-14", "2026-10-21") == 0.0


def test_one_speakers_near_identical_titles_are_a_near_duplicate_unless_one_links_the_other() -> None:
    first = _remark("a", "Robin: gauge 3 reads 40 cm high", "robin")
    again = _remark("b", "Robin: gauge 3 still reads 40 cm high", "robin")
    other = _remark("c", "Robin: gauge 3 still reads 40 cm high", "sam")
    linked = _remark("d", "Robin: gauge 3 reads 40 cm high today", "robin", restates=["[[remark/a]]"])

    found = near_duplicates([first, again, other, linked], {"remark": _KIND})

    reasons = [f.reason for f in found]
    assert any(r.startswith("remark/b: remark/a has the same said_by") and "set last_seen" in r for r in reasons)
    assert not any("remark/c" in r for r in reasons)
    assert not any(r.startswith("remark/d: remark/a") for r in reasons)


def test_a_source_lost_that_predates_provenance_is_counted_apart_from_the_other_reasons() -> None:
    from a2kay.core.vault.vault_format import PREDATES_PROVENANCE  # noqa: PLC0415
    from a2kay.services.content_checks import sources_lost  # noqa: PLC0415

    old = Entity(type="decision", id="a", fields={"source_lost": PREDATES_PROVENANCE})
    own = Entity(type="decision", id="b", fields={"source_lost": "the call was never recorded"})
    found = {f.reason.split(":")[0]: f.check for f in sources_lost([old, own])}
    assert found == {"decision/a": "provenance_predates", "decision/b": "source_lost"}


@pytest.mark.parametrize(
    ("kind", "held_title", "writing", "refused"),
    [
        ("observation", None, True, True),
        ("observation", "Robin: they moved it", True, False),
        ("observation", "Robin: it moved", True, True),
        ("observation", None, False, False),
        ("remark", None, True, False),
    ],
)
def test_a_write_refuses_a_leaning_title_only_for_an_observation_and_only_when_the_write_brings_it(
    kind: str, held_title: str | None, writing: bool, refused: bool
) -> None:
    service = ValidationService({"remark": _KIND, "observation": _KIND.model_copy(update={"name": "observation"})})
    held = Entity(type=kind, id="r", fields={"title": held_title}) if held_title is not None else None
    result = service.validate_entity(Entity(type=kind, id="r", fields={"title": "Robin: they moved it"}), held=held, writing=writing)
    assert ("unresolved_deictic" in {f.check for f in result.errors}) is refused
    assert "unresolved_deictic" in {f.check for f in (*result.errors, *result.warnings)}


@pytest.mark.parametrize(
    ("body", "plain"),
    [
        ('Robin said \\"shut\\".', 'Robin said "shut".'),
        ('Use `\\"x\\"` here.', 'Use `\\"x\\"` here.'),
        ('```\nsay(\\"hi\\")\n```\nHe said \\"go\\".', '```\nsay(\\"hi\\")\n```\nHe said "go".'),
        ("It\\'s kept: a single quote is valid markdown.", "It\\'s kept: a single quote is valid markdown."),
        ('A path C:\\\\"dir"', 'A path C:\\\\"dir"'),
        ('Already "plain".', 'Already "plain".'),
    ],
)
def test_plain_quotes_drops_the_backslash_before_a_double_quote_outside_code_and_is_idempotent(body: str, plain: str) -> None:
    assert plain_quotes(body) == plain
    assert plain_quotes(plain) == plain


def test_plain_quotes_leaves_an_odd_run_of_three_backslashes_alone_because_an_even_run_is_a_real_escaped_backslash() -> None:
    # Intended (ADR 0072): `\\"` is a backslash then a quote; telling it from a double-escaped `\"` is a guess.
    assert plain_quotes('a \\\\\\"b\\\\\\" c') == 'a \\\\\\"b\\\\\\" c'


@pytest.mark.parametrize(
    ("text", "paths"),
    [
        ("see ~/Documents/Agents/Claude/x.md.", ["~/Documents/Agents/Claude/x.md"]),
        ("at /Users/robin/a.md and /home/sam/b.md", ["/Users/robin/a.md", "/home/sam/b.md"]),
        ("C:\\Users\\robin\\a.md", ["C:\\Users\\robin\\a.md"]),
        ("https://example.com/home/robin/x.md", []),
        ("`~/code.md` and ```\n~/fenced.md\n```", []),
        ("Agents/Claude/x.md and a ratio of 3/4", []),
    ],
)
def test_local_paths_reads_each_spelling_and_skips_urls_and_code(text: str, paths: list[str]) -> None:
    assert local_paths(text) == paths


def test_a_local_path_inside_the_vault_is_no_warning(tmp_path: Path) -> None:
    doc = Entity(type="remark", id="r", fields={"title": "Remark"}, body=f"see {tmp_path}/Notes/x.md and ~/elsewhere/y.md")
    names = EntityNames([], {"remark": _KIND}, vault=tmp_path)
    found = [f for f in entity_findings(doc, _KIND, {"remark": _KIND}, names) if f.check == "local_path_outside_vault"]
    assert [f.facts["path"] for f in found if f.facts] == ["~/elsewhere/y.md"]


_CALL = EntityType(
    id=IdSpec(type="slug"),
    name="call",
    file_pattern="Calls/{slug}.md",
    shape="leaf",
    fields=(
        FieldSpec(name="title", type="string", required=True),
        FieldSpec(name="event_title", type="string"),
        FieldSpec(name="projects", type="set[link[project]]"),
    ),
)


class _Recorded(EntityNames):
    """Names over ``entities`` whose every record reads as ``text`` (``None``: no record)."""

    def __init__(self, entities: list[Entity], text: str | None) -> None:
        super().__init__(entities, {"call": _CALL})
        self._text = text

    @override
    def record_text(self, ref: str) -> RecordText | None:
        return None if self._text is None else RecordText(self._text)


@pytest.mark.parametrize(
    ("record", "project", "warned"),
    [
        ("[00:04] S2: The crane is booked.", "Dock repair", True),
        ("[00:04] S2: The dock repair starts.", "Dock repair", False),
        ("The crane is booked, a note in prose with no speaker turns.", "Dock repair", False),
        (None, "Dock repair", False),
        ("[00:04] S2: The crane is booked.", "Weekly sync", False),
    ],
)
def test_a_project_tag_is_judged_only_against_a_transcript_of_turns_and_a_name_that_can_be_heard(
    record: str | None, project: str, warned: bool
) -> None:
    call = Entity(type="call", id="c", fields={"title": "Call", "event_title": "Pier sync", "projects": ["[[project/8]]"]})
    names = _Recorded([Entity(type="project", id="8", fields={"title": project})], record)
    found = [f for f in entity_findings(call, _CALL, {"call": _CALL}, names) if f.check == "project_without_evidence"]
    assert bool(found) is warned
