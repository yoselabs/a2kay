from __future__ import annotations

import hashlib
import re
import unicodedata
from dataclasses import dataclass, field
from typing import Literal

ReviewDecision = Literal["confirmed", "waiting", "done", "not_mine", "dismissed"]

_ITEM = re.compile(r"^\s*[-*]\s+\[(?P<box>[ xX])\]\s+\((?P<owner>(?:[^()]|\([^()]*\))+)\)\s+(?P<rest>\S.*?)\s*$")
_DUE = re.compile(r"\s*📅\s*(?P<date>\d{4}-\d{2}-\d{2})\s*$")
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
    normal = _SPACE.sub(" ", unicodedata.normalize("NFC", text)).casefold().strip(_EDGE_PUNCTUATION)
    return hashlib.sha256(normal.encode()).hexdigest()[:_KEY_LENGTH]


def parse_section(section: str) -> ParsedSection:
    items: list[ActionItem] = []
    unparsed: list[str] = []
    none = False
    fenced = False
    for line in section.splitlines():
        if _FENCE.match(line):
            fenced = not fenced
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
        return None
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
