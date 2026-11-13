"""Which projects, companies and people a call may be about: the candidates (a2kay-cc0s.2).

A call's calendar title and its opening minutes are the anchor: a meeting's title usually names the client, and the
first minutes say who and what the call is for. This module finds the *candidates* from those two texts, with no model
and no writes; scoring them as evidence is the next step (a2kay-cc0s.3).

Two sources, merged:

- **Names.** Every known project, company and person is looked for in the title and the opening by its title, the
  head of its title (``Northwind`` of ``Northwind — Tailspin.ai …``) and its aliases. Spoken and stored spellings meet:
  case, diacritics, spaces and punctuation are folded, so ``Fabri Kam`` finds ``FabriKam``. A name is found as
  whole words, never inside a longer word, and a generic or tiny name never counts.
- **Search.** The vault's hybrid search, asked per kind with the title and with the opening, gives the best few more.
  It is a callable the caller passes (the job owns the adapter), so this module touches no store.

A title hit outranks an opening hit, and both outrank a result only the search gave.
"""

from __future__ import annotations

import re
import unicodedata
from typing import TYPE_CHECKING, Final, NamedTuple

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable, Sequence

#: The kinds a call is attributed to, in the order they are asked and listed.
KINDS: Final = ("project", "org", "person")
#: A source of a candidate, in the order a ``Candidate.via`` lists them.
TITLE, OPENING, SEARCH = "title", "opening", "search"
_SOURCES: Final = (TITLE, OPENING, SEARCH)

#: Words that name a kind of meeting or a kind of thing, not a client: a name made only of these is never a hit.
GENERIC: Final = frozenset(
    {
        "a", "an", "and", "the", "of", "for", "to", "in", "on", "with",
        "sync", "call", "meeting", "weekly", "daily", "monthly", "review", "update", "discussion", "session", "kick", "off",
        "project", "platform", "team", "group", "internal", "intro", "prep", "plan", "planning", "demo", "workshop",
    }
)  # fmt: skip
_MIN_COMPACT = 3
#: Em dash, en dash or hyphen between spaces; a colon, a bar, a slash; a bracket (``Atlas (internal)`` is said ``Atlas``).
_SEGMENTS = re.compile(r"\s[\u2014\u2013-]\s|[:|/()\[\]]")
_WORD = re.compile(r"[^\W_]+")


class Known(NamedTuple):
    """One project, company or person the vault holds: its ref, title and aliases (a list, or one string)."""

    ref: str
    title: str
    aliases: tuple[str, ...] | str = ()


class Candidate(NamedTuple):
    """A ref a call may be about, and which sources named it (``title``, ``opening``, ``search``, in that order)."""

    ref: str
    via: tuple[str, ...]


#: ``search(text, kind)``: refs of that kind best matching the text, best first.
type Search = Callable[[str, str], Sequence[str]]


def words(text: str) -> list[str]:
    """The folded words of ``text``: no case, no accents, no punctuation."""
    plain = "".join(ch for ch in unicodedata.normalize("NFKD", text) if not unicodedata.combining(ch))
    return _WORD.findall(plain.casefold())


def name_keys(known: Known) -> set[tuple[str, ...]]:
    """The word sequences that name ``known``: its title, each part of it a dash, colon or bracket sets apart, its aliases."""
    aliases = (known.aliases,) if isinstance(known.aliases, str) else known.aliases
    names = [known.title, *_SEGMENTS.split(known.title), *aliases]
    keys = {tuple(folded) for name in names if (folded := words(name))}
    return {k for k in keys if len("".join(k)) >= _MIN_COMPACT and not all(w in GENERIC for w in k)}


def mentions(spoken: list[str], key: tuple[str, ...]) -> bool:
    """Whether ``key`` is spoken in ``spoken``: some run of whole words spells the same letters, however it is spaced."""
    return any(_match_end(spoken, start, key) is not None for start in range(len(spoken)))


def occurrences(spoken: list[str], keys: Iterable[tuple[str, ...]]) -> list[int]:
    """The word index where each mention of any of ``keys`` starts in ``spoken``, left to right, none overlapping."""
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
    """The index after the run of whole words at ``start`` that spells ``key`` (spacing folded), or ``None``."""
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
    """The refs named in ``text``, in the order ``known`` lists them (a set would reorder between runs)."""
    spoken = words(text)
    return [k.ref for k in known if any(mentions(spoken, key) for key in name_keys(k))] if spoken else []


def candidates(
    *, event_title: str | None, opening: str, known: Sequence[Known], search: Search, per_kind: int = 5, opening_chars: int = 4000
) -> list[Candidate]:
    """The candidates for one call, title hits first, then opening hits, then what only the search gave.

    ``opening`` is the transcript's first minutes (cut to ``opening_chars``); ``event_title`` the calendar title if any.
    ``search`` is asked per kind, with the title and with the opening, for its best ``per_kind`` results each."""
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
    ranked = sorted(found.items(), key=lambda item: _rank(item[1]))  # stable: first found stays first within a rank
    return [Candidate(ref, tuple(s for s in _SOURCES if s in via)) for ref, via in ranked]


def _rank(via: set[str]) -> int:
    return 0 if TITLE in via else 1 if OPENING in via else 2


def _top(refs: Iterable[str], count: int) -> list[str]:
    return list(refs)[:count]


__all__ = ["GENERIC", "KINDS", "Candidate", "Known", "Search", "candidates", "mentions", "name_keys", "occurrences", "words"]
