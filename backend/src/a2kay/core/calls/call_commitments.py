"""The rules that turn what a model said about a call into task fields (ADR 0075, amendment 2026-11-25).

The model gives words: a name or a speaker label, a date phrase, a project it thinks it heard, a quote. Every
field and link of the filed task is decided here from those words and the :class:`CallPack`, never taken on
the model's say-so:

- a person link comes only from a resolved speaker or a person the pack names; an unmatched label is text;
- a project is the parent when the call has exactly that one confirmed roster project, whether or not the model named
  it (a2kay-ptj9.4 reverses "the model said null means root" for a single-project call: the call's own attribution
  is not a guess), or when the item's words name the model's choice; anything else is the root;
- a date resolves against the call's own date; words that name a period give the period's last day, approximate;
- a quote must be in the transcript, and its place (``at``) is read from the line it is on, so the key a re-read
  matches by does not depend on what the model wrote.

Pure functions over plain data: no vault, no model.
"""

from __future__ import annotations

import calendar
import re
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import TYPE_CHECKING, cast

if TYPE_CHECKING:
    from collections.abc import Iterable, Mapping


def _text_or_none(value: object) -> str | None:
    return value if isinstance(value, str) else None


@dataclass(frozen=True)
class PackProject:
    """A roster project the filing may choose: its ref, its title and the names it answers to."""

    ref: str
    title: str
    aliases: tuple[str, ...] = ()


@dataclass(frozen=True)
class PackPerson:
    """A person the call may name: ref, title, aliases and the roster projects they stand in for."""

    ref: str
    title: str
    aliases: tuple[str, ...] = ()
    projects: tuple[str, ...] = ()


@dataclass(frozen=True)
class PackSpeaker:
    """A label in the transcript and the person it is, when it is one; an unmatched label keeps no person."""

    label: str
    person: str | None = None


@dataclass(frozen=True)
class CallPack:
    """What the reading of one call knows around it: plain data the prompt embeds; no model call builds it.

    ``confirmed_projects`` are the call's own project links (roster or not); ``call_date`` anchors relative dates.
    """

    call_date: date
    roster: tuple[PackProject, ...] = ()
    people: tuple[PackPerson, ...] = ()
    speakers: tuple[PackSpeaker, ...] = ()
    confirmed_projects: tuple[str, ...] = ()

    @property
    def unmatched(self) -> tuple[str, ...]:
        return tuple(s.label for s in self.speakers if s.person is None)


# --- who ---------------------------------------------------------------------------------


def _key(text: str) -> str:
    return " ".join(text.casefold().split())


def resolve_party(said: str | None, pack: CallPack) -> tuple[str | None, str | None]:
    """``(person ref, label)`` for a name or label the model gave: the ref when a resolved speaker or a pack person
    answers to it, else ``(None, the words as said)`` so the text is kept and no link is written."""
    if said is None or not said.strip():
        return None, None
    wanted = _key(said)
    for speaker in pack.speakers:
        if _key(speaker.label) == wanted:
            return (speaker.person, None) if speaker.person else (None, speaker.label)
    for person in pack.people:
        if wanted in {_key(person.title), *(_key(a) for a in person.aliases)}:
            return person.ref, None
    return None, said.strip()


# --- which project -----------------------------------------------------------------------


def names(words: str, project: PackProject) -> bool:
    """Whether ``words`` name the project: its title or an alias as whole words."""
    text = _key(words)
    return any(re.search(rf"(?<!\w){re.escape(_key(n))}(?!\w)", text) for n in (project.title, *project.aliases) if n.strip())


def choose_parent(chosen: str | None, words: str, pack: CallPack) -> str | None:
    """The roster project to file under, or ``None`` for the root.

    The model's choice stands only when it is on the roster and either the call has exactly that one confirmed
    project or the item's words name it. When the model chose nothing and the call has exactly one confirmed project
    that is on the roster, the item goes under it (a2kay-ptj9.4; this reverses "null means root" for that call: the
    call's own attribution is not a guess). Otherwise unsure is the root."""
    project = next((p for p in pack.roster if p.ref == chosen), None)
    if project is None:
        if chosen is None and len(pack.confirmed_projects) == 1:
            return next((p.ref for p in pack.roster if p.ref == pack.confirmed_projects[0]), None)
        return None
    if pack.confirmed_projects == (project.ref,) or names(words, project):
        return project.ref
    return None


# --- the quote ---------------------------------------------------------------------------

_STAMP = re.compile(r"^\[(?P<at>(?:\d+:)?\d{1,3}:\d{2})\]")


def locate(quote: str, transcript: str) -> str | None:
    """The stamp of the transcript line holding ``quote`` (as the transcript prints it), else ``None``.

    A line without a stamp takes the stamp of the nearest line above it. Whitespace may differ; words may not."""
    wanted = _key(quote)
    if not wanted:
        return None
    at: str | None = None
    for line in transcript.splitlines():
        if (m := _STAMP.match(line)) is not None:
            at = m.group("at")
        if wanted in _key(line):
            return at
    return None


# --- when --------------------------------------------------------------------------------

_WEEKDAYS = {name.casefold(): i for i, name in enumerate(calendar.day_name)}
_MONTHS = {name.casefold(): i for i, name in enumerate(calendar.month_name) if name}
_NUMBERS = {w: i for i, w in enumerate(("zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten"))}


@dataclass(frozen=True)
class Due:
    day: date
    approximate: bool = False


def _month_end(year: int, month: int) -> date:
    return date(year, month, calendar.monthrange(year, month)[1])


def _month(name: str, today: date) -> tuple[int, int]:
    month = _MONTHS[name]
    return (today.year if month >= today.month else today.year + 1), month


def _friday(of: date) -> date:
    return of + timedelta(days=4 - of.weekday())


def resolve_due(words: str | None, today: date) -> Due | None:  # noqa: C901, PLR0911, PLR0912
    """The day ``words`` name, said on ``today`` (the call's own date), or ``None`` when they name none.

    A weekday is its next occurrence after today (``next friday`` is that day of the following week); a month
    alone, ``next week``, ``this week``, ``end of the month`` and ``next month`` name a period, so the result is the
    period's last working or calendar day, approximate; a month and a day, an ISO date, ``today``, ``tomorrow`` and
    ``in N days or weeks`` name a day."""
    if words is None or not words.strip():
        return None
    text = " ".join(words.casefold().replace(",", " ").split())
    if m := re.search(r"\b(\d{4})-(\d{2})-(\d{2})\b", text):
        try:
            return Due(date(int(m[1]), int(m[2]), int(m[3])))
        except ValueError:
            return None
    if re.search(r"\bday after tomorrow\b", text):
        return Due(today + timedelta(days=2))
    if re.search(r"\btomorrow\b", text):
        return Due(today + timedelta(days=1))
    if re.search(r"\b(?:today|tonight|eod)\b", text):
        return Due(today)
    if m := re.search(r"\bin (\d+|" + "|".join(_NUMBERS) + r") (day|week)s?\b", text):
        n = int(m[1]) if m[1].isdigit() else _NUMBERS[m[1]]
        return Due(today + timedelta(days=n * (7 if m[2] == "week" else 1)))
    if re.search(r"\bnext week\b", text):
        return Due(_friday(today + timedelta(days=7)), approximate=True)
    if re.search(r"\b(?:this week|end of (?:the )?week)\b", text):
        return Due(max(_friday(today), today), approximate=True)
    if re.search(r"\bnext month\b", text):
        year, month = (today.year + (today.month == 12), today.month % 12 + 1)
        return Due(_month_end(year, month), approximate=True)
    if re.search(r"\b(?:this month|end of (?:the )?month)\b", text):
        return Due(_month_end(today.year, today.month), approximate=True)
    month_name = next((n for n in _MONTHS if re.search(rf"\b{n}\b", text)), None)
    if month_name is not None:
        year, month = _month(month_name, today)
        day = re.search(rf"\b{month_name}\s+(\d{{1,2}})(?:st|nd|rd|th)?\b|\b(\d{{1,2}})(?:st|nd|rd|th)?\s+(?:of\s+)?{month_name}\b", text)
        if day is not None:
            try:
                return Due(date(year, month, int(day[1] or day[2])))
            except ValueError:
                return None
        return Due(_month_end(year, month), approximate=True)
    for name, index in _WEEKDAYS.items():
        if re.search(rf"\b{name}\b", text):
            if re.search(rf"\bnext {name}\b", text):
                monday = today - timedelta(days=today.weekday()) + timedelta(days=7)
                return Due(monday + timedelta(days=index))
            ahead = (index - today.weekday() - 1) % 7 + 1
            return Due(today + timedelta(days=ahead))
    return None


@dataclass(frozen=True)
class Candidate:
    """One commitment as the job will file it: every field decided, nothing left to the model."""

    conversation: str
    title: str
    quote: str
    at: str | None
    parent: str | None
    assignee: str | None
    owed_to: tuple[str, ...]
    owed_by: str | None
    firmness: str
    due: str | None
    due_approximate: bool
    sensitivity: str | None = None

    @classmethod
    def from_payload(cls, raw: Mapping[str, object]) -> Candidate:
        """The candidate an ask carried in its payload, back as it was filed into it."""
        return cls(
            conversation=str(raw["conversation"]),
            title=str(raw["title"]),
            quote=str(raw["quote"]),
            at=_text_or_none(raw.get("at")),
            parent=_text_or_none(raw.get("parent")),
            assignee=_text_or_none(raw.get("assignee")),
            owed_to=tuple(str(r) for r in cast("list[object]", owed_to)) if isinstance(owed_to := raw.get("owed_to"), list) else (),
            owed_by=_text_or_none(raw.get("owed_by")),
            firmness=str(raw["firmness"]),
            due=_text_or_none(raw.get("due")),
            due_approximate=bool(raw.get("due_approximate")),
            sensitivity=_text_or_none(raw.get("sensitivity")),
        )


# --- what is already filed ---------------------------------------------------------------

_STOP = frozenset(
    ["the", "and", "for", "with", "from", "that", "this", "will", "have", "into", "about", "send", "give", "get", "make", "review", "check"]
)


def tokens(text: str) -> frozenset[str]:
    """The words of ``text`` that say what it is about: long enough, not a stop word."""
    return frozenset(w for w in re.findall(r"\w+", text.casefold()) if len(w) > 3 and w not in _STOP)


@dataclass(frozen=True)
class Filed:
    """What the filing needs to know about a task already in the vault."""

    ref: str
    title: str
    status: str | None
    derived_from: tuple[str, ...] = ()
    excerpts: tuple[tuple[str, str | None, str | None], ...] = field(default=())  # (record, at, quote)
    assignee: str | None = None


def derived_here(filed: Filed, conversation: str) -> bool:
    return conversation in filed.derived_from


def already_filed(filed: Iterable[Filed], conversation: str, at: str | None, quote: str) -> Filed | None:
    """The task that already holds this saying: its excerpt is of this conversation and has this quote, or sits at this
    place and its words overlap this quote's (one holds the other).

    The place alone is not a match (a2kay-ptj9.4): two commitments said in one speaker turn share a stamp, and the second
    was dropped as already filed. Words that overlap still match, so a re-read that quotes a longer or shorter piece of
    the same sentence files nothing new."""
    wanted = _key(quote)
    for task in filed:
        for record, held_at, held_quote in task.excerpts:
            if record != conversation or held_quote is None:
                continue
            held = _key(held_quote)
            if held == wanted or (at is not None and held_at == at and wanted and (wanted in held or held in wanted)):
                return task
    return None


def near(candidate_title: str, candidate_assignee: str | None, tasks: Iterable[Filed], conversation: str, *, limit: int = 5) -> list[Filed]:
    """Live tasks that may be the same commitment: two shared content words, or one with the same assignee.

    A task already derived from this conversation is another saying in the same call, never a restatement."""
    mine = tokens(candidate_title)
    scored: list[tuple[int, Filed]] = []
    for task in tasks:
        if task.status not in {"proposed", "open", "doing"} or derived_here(task, conversation):
            continue
        shared = len(mine & tokens(task.title))
        if shared >= 2 or (shared >= 1 and candidate_assignee is not None and task.assignee == candidate_assignee):
            scored.append((shared, task))
    scored.sort(key=lambda pair: -pair[0])
    return [task for _, task in scored[:limit]]
