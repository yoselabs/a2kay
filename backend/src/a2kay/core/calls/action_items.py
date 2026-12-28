"""The Action items grammar of a conversation's minutes, and the key of one line (ADR 0075).

A line is ``- [ ] (owner) text`` or ``- [x] (owner) text``, with an optional trailing ``📅 YYYY-MM-DD``
(the shape Obsidian Tasks reads). Everything else under the heading is **unparsed**, never dropped:
a reader that skipped a line it could not read would lose an action item silently. An explicit
``_(none)_`` / ``None.`` says there are no items, which is not the same as a section nobody read.

The **key** of a line names it across edits and re-imports: the NFC, case-folded, whitespace-collapsed
text with the checkbox state, the owner label, the date token and the trailing punctuation left out.
A done tick, a relabelled owner or an added date is the same line; a changed word is a new one.
Pure: no I/O, no ontology.
"""

from __future__ import annotations

import hashlib
import re
import unicodedata
from dataclasses import dataclass, field
from typing import Literal

ReviewDecision = Literal["confirmed", "waiting", "done", "not_mine", "dismissed"]

#: ``- [ ] (owner) text`` — a ``-`` or ``*`` bullet, a box, a parenthesised owner, the text.
_ITEM = re.compile(r"^\s*[-*]\s+\[(?P<box>[ xX])\]\s+\((?P<owner>(?:[^()]|\([^()]*\))+)\)\s+(?P<rest>\S.*?)\s*$")
#: A trailing ``📅 2026-11-12``.
_DUE = re.compile(r"\s*📅\s*(?P<date>\d{4}-\d{2}-\d{2})\s*$")
#: A line that only says there is nothing to do.
_NONE = re.compile(r"^\s*(?:_\(none\)_|none\.?)\s*$", re.IGNORECASE)
_HEADING = re.compile(r"^\s{0,3}#{1,6}\s")
_FENCE = re.compile(r"^\s{0,3}(```|~~~)")
_SPACE = re.compile(r"\s+")
_KEY_LENGTH = 12
_EDGE_PUNCTUATION = " \t.,;:!?"


@dataclass(frozen=True)
class ActionItem:
    """One conforming line."""

    state: Literal["open", "done"]
    owner: str
    text: str
    due: str | None
    key: str
    quote: str


@dataclass(frozen=True)
class ParsedSection:
    """What a section holds: its items, the lines it could not read, and whether it said ``none``."""

    items: list[ActionItem] = field(default_factory=list)
    unparsed: list[str] = field(default_factory=list)
    none: bool = False


def line_key(text: str) -> str:
    """The key of an item's text: a short hex digest of its normalised form."""
    normal = _SPACE.sub(" ", unicodedata.normalize("NFC", text)).casefold().strip(_EDGE_PUNCTUATION)
    return hashlib.sha256(normal.encode()).hexdigest()[:_KEY_LENGTH]


def parse_section(section: str) -> ParsedSection:
    """Read an Action items section (its heading included) into items, unparsed lines and the ``none`` flag."""
    items: list[ActionItem] = []
    unparsed: list[str] = []
    none = False
    fenced = False
    for line in section.splitlines():
        if _FENCE.match(line):
            fenced = not fenced  # a code block is no item and no stray line
            continue
        if fenced or not line.strip() or _HEADING.match(line):
            continue
        if _NONE.match(line):
            none = True
            continue
        item = _item(line)
        if item is None:
            unparsed.append(line)
        else:
            items.append(item)
    return ParsedSection(items, unparsed, none)


def _item(line: str) -> ActionItem | None:
    found = _ITEM.match(line)
    if found is None:
        return None
    rest = found["rest"]
    due: str | None = None
    stamp = _DUE.search(rest)
    if stamp is not None:
        due = stamp["date"]
        rest = rest[: stamp.start()].rstrip()
    elif "📅" in rest:
        return None  # a date token that is not a date is a line to look at, not a task with a stray emoji
    if not rest:
        return None
    return ActionItem(
        state="done" if found["box"] in "xX" else "open",
        owner=found["owner"].strip(),
        text=rest,
        due=due,
        key=line_key(rest),
        quote=line.strip(),
    )
