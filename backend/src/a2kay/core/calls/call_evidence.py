"""How strongly a call's words support one project, company or person (a2kay-cc0s.3).

Pure scoring of one candidate (``call_attribution`` finds them): no model, no store. The evidence is what the call
says, counted three ways: whether the calendar title names it, how many times the transcript names it, and in how many
distinct turns. Turns, not tokens: a monologue that repeats one name is one turn, so it stays weak.

Tiers:

- ``strong``: the title names it, or at least ``STRONG_MENTIONS`` mentions across at least ``STRONG_TURNS`` turns.
- ``weak``: named once or twice, or three times in one turn. An ask for the owner, never a link.
- ``none``: never named.

A first name alone names a person only when it is unambiguous: no other known person shares it, or the call's matched
project or company (``scope``) holds this person and no other person sharing it.
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING, Final, Literal, NamedTuple

from a2kay.core.calls.call_attribution import GENERIC, Known, mentions, name_keys, occurrences, words

if TYPE_CHECKING:
    from collections.abc import Collection, Sequence

type Tier = Literal["strong", "weak", "none"]

STRONG_MENTIONS: Final = 3
STRONG_TURNS: Final = 2
_MIN_FIRST_NAME = 3
_PERSON: Final = "person/"


class Turn(NamedTuple):
    """One speaker turn of a transcript: when it starts (seconds), who speaks and what is said."""

    at: int
    speaker: str
    text: str


class Evidence(NamedTuple):
    """What a call says about one candidate: title hit, mention count, distinct turns, first mention (seconds), tier."""

    ref: str
    in_title: bool
    mentions: int
    segments: int
    first_at: int | None
    tier: Tier


_TURN_LINE = re.compile(r"^\[(?:(\d+):)?(\d{1,2}):(\d{2})\]\s*([^:\n\]]{1,40}):\s*(.*)$")
_ANY_STAMP = re.compile(r"^\[(?:\d+:)?\d{1,2}:\d{2}\]")


def parse_turns(text: str) -> list[Turn]:
    """A transcript's ``[MM:SS] speaker: words`` lines as turns; a line with no stamp continues the turn above it.

    Anything before the first turn (front matter) and a ``--- ... ---`` marker is dropped. A stamped line that names
    no speaker is not a turn and ends the one above."""
    turns: list[Turn] = []
    open_turn = False
    for line in text.splitlines():
        if match := _TURN_LINE.match(line):
            hours, minutes, seconds, speaker, said = match.groups()
            at = int(hours or 0) * 3600 + int(minutes) * 60 + int(seconds)
            turns.append(Turn(at, speaker.strip(), said.strip()))
            open_turn = True
        elif open_turn and line.strip() and not line.startswith("---") and not _ANY_STAMP.match(line):
            turns[-1] = turns[-1]._replace(text=f"{turns[-1].text} {line.strip()}")
        else:
            open_turn = False
    return turns


def _first_name(known: Known) -> str | None:
    """The folded first word of a person's title when it is long and specific enough to be a name; else ``None``."""
    first = (words(known.title) or [""])[0]
    return first if len(first) >= _MIN_FIRST_NAME and first not in GENERIC else None


def _first_name_is_unique(known: Known, first: str, rivals: Sequence[Known], scope: Collection[str] | None) -> bool:
    sharing = [r.ref for r in rivals if r.ref != known.ref and _first_name(r) == first]
    if not sharing:
        return True
    return scope is not None and known.ref in scope and not any(ref in scope for ref in sharing)


def _keys(known: Known, rivals: Sequence[Known], scope: Collection[str] | None) -> set[tuple[str, ...]]:
    keys = name_keys(known)
    if known.ref.startswith(_PERSON) and (first := _first_name(known)) and _first_name_is_unique(known, first, rivals, scope):
        keys.add((first,))
    return keys


def tier(*, in_title: bool, count: int, turns: int, strong_mentions: int = STRONG_MENTIONS, strong_turns: int = STRONG_TURNS) -> Tier:
    """The tier of a title hit and ``count`` mentions over ``turns`` distinct turns, against the strong bar given."""
    if in_title or (count >= strong_mentions and turns >= strong_turns):
        return "strong"
    return "weak" if count else "none"


def score(
    known: Known,
    *,
    event_title: str | None,
    turns: Sequence[Turn],
    rivals: Sequence[Known] = (),
    scope: Collection[str] | None = None,
    strong_mentions: int = STRONG_MENTIONS,
    strong_turns: int = STRONG_TURNS,
) -> Evidence:
    """The evidence for ``known`` in a call.

    ``rivals`` are the other people the vault holds (for the first-name rule; ignored for projects and companies);
    ``scope`` the refs of the people on the call's matched project or company, if there is one. ``strong_mentions`` and
    ``strong_turns`` are the bar for ``strong`` by mentions alone (the evals sweep it; the job keeps the default)."""
    keys = _keys(known, rivals, scope)
    title_words = words(event_title or "")
    in_title = any(mentions(title_words, key) for key in keys)
    per_turn = [(turn.at, len(occurrences(words(turn.text), keys))) for turn in turns]
    named = [(at, count) for at, count in per_turn if count]
    return Evidence(
        ref=known.ref,
        in_title=in_title,
        mentions=sum(count for _, count in named),
        segments=len(named),
        first_at=min((at for at, _ in named), default=None),
        tier=tier(
            in_title=in_title,
            count=sum(count for _, count in named),
            turns=len(named),
            strong_mentions=strong_mentions,
            strong_turns=strong_turns,
        ),
    )


__all__ = ["STRONG_MENTIONS", "STRONG_TURNS", "Evidence", "Tier", "Turn", "parse_turns", "score", "tier"]
