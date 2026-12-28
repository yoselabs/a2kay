"""The rules that turn what a model said about a call into task fields (ADR 0075, amendment 2026-11-25)."""

from __future__ import annotations

from datetime import date

import pytest

from a2kay.core.calls.call_commitments import (
    CallPack,
    Due,
    Filed,
    PackPerson,
    PackProject,
    PackSpeaker,
    already_filed,
    choose_parent,
    locate,
    near,
    resolve_due,
    resolve_party,
)

MONDAY = date(2026, 2, 2)
FRIDAY = date(2026, 2, 6)
ACME = PackProject("project/acme-portal", "Acme Portal", ("Acme",))
FABRIKAM = PackProject("project/fabrikam-migration", "Fabrikam Migration", ("Fabrikam",))
ADA = PackPerson("person/ada-example", "Ada Example", ("Ada",))
BO = PackPerson("person/bo-sample", "Bo Sample")


def pack(*, confirmed: tuple[str, ...] = ()) -> CallPack:
    speakers = (PackSpeaker("P20", ADA.ref), PackSpeaker("P39"))
    return CallPack(MONDAY, roster=(ACME, FABRIKAM), people=(ADA, BO), speakers=speakers, confirmed_projects=confirmed)


@pytest.mark.parametrize(
    ("words", "today", "expected"),
    [
        ("by Friday", MONDAY, Due(FRIDAY)),
        ("Friday", FRIDAY, Due(date(2026, 2, 13))),  # said on a Friday: the next one, never today
        ("by Monday", MONDAY, Due(date(2026, 2, 9))),
        ("next Friday", MONDAY, Due(date(2026, 2, 13))),
        ("next Monday", date(2026, 2, 4), Due(date(2026, 2, 9))),
        ("tomorrow", MONDAY, Due(date(2026, 2, 3))),
        ("today", MONDAY, Due(MONDAY)),
        ("in two weeks", MONDAY, Due(date(2026, 2, 16))),
        ("in 3 days", MONDAY, Due(date(2026, 2, 5))),
        ("in February", MONDAY, Due(date(2026, 2, 28), approximate=True)),
        ("in February", date(2028, 1, 31), Due(date(2028, 2, 29), approximate=True)),  # a leap year
        ("in January", MONDAY, Due(date(2027, 1, 31), approximate=True)),  # the month is behind: next year's
        ("by March 14", MONDAY, Due(date(2026, 3, 14))),
        ("14th of March", MONDAY, Due(date(2026, 3, 14))),
        ("2026-03-01", MONDAY, Due(date(2026, 3, 1))),
        ("next week", MONDAY, Due(date(2026, 2, 13), approximate=True)),
        ("this week", date(2026, 2, 7), Due(date(2026, 2, 7), approximate=True)),  # a Saturday: no earlier than the call
        ("end of the month", MONDAY, Due(date(2026, 2, 28), approximate=True)),
        ("next month", date(2026, 12, 3), Due(date(2027, 1, 31), approximate=True)),
        ("when it is ready", MONDAY, None),
        ("", MONDAY, None),
        (None, MONDAY, None),
        ("February 30", MONDAY, None),
    ],
)
def test_resolve_due(words: str | None, today: date, expected: Due | None) -> None:
    assert resolve_due(words, today) == expected


@pytest.mark.parametrize(
    ("said", "expected"),
    [
        ("P20", ("person/ada-example", None)),
        ("p20", ("person/ada-example", None)),
        ("P39", (None, "P39")),  # a label nobody matched is text, never a link
        ("Bo Sample", ("person/bo-sample", None)),
        ("ada", ("person/ada-example", None)),
        ("Cy Placeholder", (None, "Cy Placeholder")),
        ("me", (None, "me")),
        ("", (None, None)),
        (None, (None, None)),
    ],
)
def test_resolve_party(said: str | None, expected: tuple[str | None, str | None]) -> None:
    assert resolve_party(said, pack()) == expected


@pytest.mark.parametrize(
    ("chosen", "words", "confirmed", "expected"),
    [
        (ACME.ref, "send the Acme Portal plan", (), ACME.ref),  # the words name it
        (ACME.ref, "send the Acme plan", (), ACME.ref),  # an alias names it
        (ACME.ref, "send the plan", (ACME.ref,), ACME.ref),  # the call's one confirmed project
        (ACME.ref, "send the plan", (ACME.ref, FABRIKAM.ref), None),  # two confirmed, none named: unsure
        (ACME.ref, "send the plan", (FABRIKAM.ref,), None),  # the model disagrees with the call
        (ACME.ref, "send the plan", (), None),
        ("project/zephyr-billing", "Zephyr Billing invoice", ("project/zephyr-billing",), None),  # off the roster
        (None, "Acme Portal", (ACME.ref,), ACME.ref),  # the model chose none, the call has one project (a2kay-ptj9.4)
        (None, "send the plan", (ACME.ref,), ACME.ref),
        (None, "send the plan", (ACME.ref, FABRIKAM.ref), None),  # two projects: root
        (None, "send the plan", (), None),  # none: root
        (None, "send the plan", ("project/zephyr-billing",), None),  # one project, off the roster: root
        (ACME.ref, "the Acmeville plan", (), None),  # whole words only
    ],
)
def test_choose_parent(chosen: str | None, words: str, confirmed: tuple[str, ...], expected: str | None) -> None:
    assert choose_parent(chosen, words, pack(confirmed=confirmed)) == expected


def test_locate_reads_the_stamp_of_the_line_the_quote_is_on() -> None:
    transcript = "[00:10] P20: I'll send Bo   the plan.\n\ncontinued here\n[01:02:33] P21: Done."
    assert locate("I'll send Bo the plan.", transcript) == "00:10"
    assert locate("continued here", transcript) == "00:10"
    assert locate("Done.", transcript) == "01:02:33"
    assert locate("never said", transcript) is None
    assert locate("  ", transcript) is None


CONVERSATION = "conversation/2026-02-02_10-00-00Z"
FILED = Filed(
    "task/1",
    "Send the rollout plan",
    "proposed",
    derived_from=(CONVERSATION,),
    excerpts=((CONVERSATION, "00:10", "I'll send the plan."),),
    assignee=ADA.ref,
)


def test_already_filed_matches_by_conversation_and_place_or_quote() -> None:
    assert already_filed([FILED], CONVERSATION, "00:10", "send the plan") is FILED  # the same place, words that overlap
    assert already_filed([FILED], CONVERSATION, None, "I'll  send the plan.") is FILED
    # two commitments in one speaker turn share a place: the second is not the first (a2kay-ptj9.4)
    assert already_filed([FILED], CONVERSATION, "00:10", "other words") is None
    assert already_filed([FILED], CONVERSATION, "00:11", "something else") is None
    assert already_filed([FILED], "conversation/other", "00:10", "I'll send the plan.") is None


def test_near_lists_live_tasks_of_other_calls_that_share_words() -> None:
    other = "conversation/2026-02-04_10-00-00Z"
    done = Filed("task/2", "Send the rollout plan", "done", derived_from=(other,))
    live = Filed("task/3", "Send the rollout plan", "open", derived_from=(other,), assignee=BO.ref)
    unrelated = Filed("task/4", "Book the venue", "open", derived_from=(other,))
    single = Filed("task/5", "Update the rollout schedule", "open", derived_from=(other,), assignee=ADA.ref)
    assert near("Send the Acme rollout plan", None, [FILED, done, live, unrelated, single], other) == [FILED]
    assert near("Send the Acme rollout plan", None, [FILED, done, live, unrelated, single], CONVERSATION) == [live]
    # one shared word is enough only with the same assignee
    assert near("Rollout checklist", ADA.ref, [single], CONVERSATION) == [single]
    assert near("Rollout checklist", BO.ref, [single], CONVERSATION) == []
