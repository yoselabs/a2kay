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
    at: int
    speaker: str
    text: str


class Evidence(NamedTuple):
    ref: str
    in_title: bool
    mentions: int
    segments: int
    first_at: int | None
    tier: Tier


_TURN_LINE = re.compile(r"^\[(?:(\d+):)?(\d{1,2}):(\d{2})\]\s*([^:\n\]]{1,40}):\s*(.*)$")
_ANY_STAMP = re.compile(r"^\[(?:\d+:)?\d{1,2}:\d{2}\]")


def parse_turns(text: str) -> list[Turn]:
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
