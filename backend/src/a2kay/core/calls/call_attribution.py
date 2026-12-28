from __future__ import annotations

import re
import unicodedata
from typing import TYPE_CHECKING, Final, NamedTuple

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable, Sequence

KINDS: Final = ("project", "org", "person")
TITLE, OPENING, SEARCH = "title", "opening", "search"
_SOURCES: Final = (TITLE, OPENING, SEARCH)

GENERIC: Final = frozenset(
    {
        "a", "an", "and", "the", "of", "for", "to", "in", "on", "with",
        "sync", "call", "meeting", "weekly", "daily", "monthly", "review", "update", "discussion", "session", "kick", "off",
        "project", "platform", "team", "group", "internal", "intro", "prep", "plan", "planning", "demo", "workshop",
    }
)  # fmt: skip
_MIN_COMPACT = 3
_SEGMENTS = re.compile(r"\s[\u2014\u2013-]\s|[:|/()\[\]]")
_WORD = re.compile(r"[^\W_]+")


class Known(NamedTuple):
    ref: str
    title: str
    aliases: tuple[str, ...] | str = ()


class Candidate(NamedTuple):
    ref: str
    via: tuple[str, ...]


type Search = Callable[[str, str], Sequence[str]]


def words(text: str) -> list[str]:
    plain = "".join(ch for ch in unicodedata.normalize("NFKD", text) if not unicodedata.combining(ch))
    return _WORD.findall(plain.casefold())


def name_keys(known: Known) -> set[tuple[str, ...]]:
    aliases = (known.aliases,) if isinstance(known.aliases, str) else known.aliases
    names = [known.title, *_SEGMENTS.split(known.title), *aliases]
    keys = {tuple(folded) for name in names if (folded := words(name))}
    return {k for k in keys if len("".join(k)) >= _MIN_COMPACT and not all(w in GENERIC for w in k)}


def mentions(spoken: list[str], key: tuple[str, ...]) -> bool:
    return any(_match_end(spoken, start, key) is not None for start in range(len(spoken)))


def occurrences(spoken: list[str], keys: Iterable[tuple[str, ...]]) -> list[int]:
    found: list[int] = []
    start = 0
    while start < len(spoken):
        ends = [end for key in keys if (end := _match_end(spoken, start, key)) is not None]
        if ends:
            found.append(start)
            start = max(ends)
        else:
            start += 1
    return found


def _match_end(spoken: list[str], start: int, key: tuple[str, ...]) -> int | None:
    target = "".join(key)
    joined = ""
    for end in range(start, min(start + len(key) + 2, len(spoken))):
        joined += spoken[end]
        if joined == target:
            return end + 1
        if len(joined) >= len(target):
            break
    return None


def _hit(text: str, known: Sequence[Known]) -> list[str]:
    spoken = words(text)
    return [k.ref for k in known if any(mentions(spoken, key) for key in name_keys(k))] if spoken else []


def candidates(
    *, event_title: str | None, opening: str, known: Sequence[Known], search: Search, per_kind: int = 5, opening_chars: int = 4000
) -> list[Candidate]:
    title = (event_title or "").strip()
    start = opening[:opening_chars].strip()
    found: dict[str, set[str]] = {}
    for source, text in ((TITLE, title), (OPENING, start)):
        for ref in _hit(text, known):
            found.setdefault(ref, set()).add(source)
    for kind in KINDS:
        for text in (title, start):
            if text:
                for ref in _top(search(text, kind), per_kind):
                    found.setdefault(ref, set()).add(SEARCH)
    ranked = sorted(found.items(), key=lambda item: _rank(item[1]))
    return [Candidate(ref, tuple(s for s in _SOURCES if s in via)) for ref, via in ranked]


def _rank(via: set[str]) -> int:
    return 0 if TITLE in via else 1 if OPENING in via else 2


def _top(refs: Iterable[str], count: int) -> list[str]:
    return list(refs)[:count]


__all__ = ["GENERIC", "KINDS", "Candidate", "Known", "Search", "candidates", "mentions", "name_keys", "occurrences", "words"]
