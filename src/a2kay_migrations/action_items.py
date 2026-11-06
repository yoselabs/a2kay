"""A conversation's Action items brought into the grammar (ADR 0075, vault format 8): a step of ``a2kay migrate``.

From format 8 a write whose Action items section holds a line outside ``- [ ] (owner) text`` is refused
(:mod:`a2kay.core.action_items`). The minutes written before the rule follow no rule at all, so this step
rewrites each of their sections, and **no item is dropped**: a plain bullet, a star, a numbered line, a box with
no owner and a line of prose all become an item. Where the step had to guess it says so, line by line, for the
owner to look at:

- ``owner not named``: the line named nobody, so the owner is ``others``;
- ``owner taken from the sentence``: ``Ana Ortiz: send it`` became ``(others — Ana Ortiz)``; the step cannot know
  that a name is the vault's own owner (who is ``me``), so every such line is flagged;
- ``was prose``: a line that was no bullet at all;
- ``date was not a date``: ``📅 tomorrow`` lost its emoji and kept its words.

An explicit ``None.`` / ``- None`` becomes ``_(none)_``. A heading that is not exactly ``Action items`` (a
``Action items — none formally agreed``) is another section and is not touched. The edit is on the section's lines
only, so nothing else in a hand-written note moves; a second run changes nothing and says nothing.
"""

from __future__ import annotations

import os
import re
from typing import TYPE_CHECKING, Final

from a2kay.core.action_items import parse_section

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

    from a2kay.core.layout import VaultLayout

_FRONT = re.compile(r"\A---[ \t]*\r?\n(?P<front>.*?)\r?\n---[ \t]*(?:\r?\n|\Z)", re.DOTALL)
_CONVERSATION = re.compile(r"^type:[ \t]*['\"]?conversation['\"]?[ \t]*$", re.MULTILINE)
_HEADING = re.compile(r"^\s{0,3}(?P<hashes>#{1,6})\s+(?P<title>.*?)\s*#*\s*$")
_FENCE = re.compile(r"^\s{0,3}(```|~~~)")
_LEAD = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+")
_BOX = re.compile(r"^\[(?P<mark>[ xX]?)\]\s*")
_OWNER = re.compile(r"^\((?P<owner>[^()]+)\)\s*")
_NAMED = re.compile(r"^(?P<name>[A-Z][\w'\u2019-]*(?: [A-Z][\w'\u2019-]*){0,2}):\s+(?P<text>\S.*)$")
_DATE = re.compile(r"\s*📅\s*(?P<date>\d{4}-\d{2}-\d{2})\s*$")
_STRAY_DATE = re.compile(r"\s*📅\s*(?P<words>.*)$")
_NONE = re.compile(r"^\s*(?:[-*+]\s+)?(?:_\(none\)_|\(none\)|none\.?)\s*$", re.IGNORECASE)
NONE_LINE: Final = "_(none)_"
#: How many flagged lines the run names before it only counts the rest.
_NAMED_LINES = 300


def normalise_line(line: str, me: frozenset[str] = frozenset()) -> tuple[str, str | None]:
    """The line in the grammar, and what the step had to guess to get it there (``None``: nothing).

    ``me`` holds the case-folded names of the vault's owner: ``Denis: send it`` is then ``(me)``, no guess to flag.
    """
    if not line.strip():
        return line, None
    if _NONE.match(line):
        return NONE_LINE, None
    if len(parse_section(line).items) == 1:
        return line, None
    was_prose = _LEAD.match(line) is None and _BOX.match(line.strip()) is None
    rest = _LEAD.sub("", line, count=1).strip()
    box = _BOX.match(rest)
    done = box is not None and box["mark"] in "xX" and box["mark"] != ""
    if box is not None:
        rest = rest[box.end() :]
    owner, rest, flags = _owner(rest, me)
    due = ""
    dated = _DATE.search(rest)
    if dated is not None:
        due, rest = f" 📅 {dated['date']}", rest[: dated.start()].rstrip()
    else:
        stray = _STRAY_DATE.search(rest)
        if stray is not None:
            words = stray["words"].strip()
            rest = rest[: stray.start()].rstrip() + (f" (due: {words})" if words else "")
            flags.append("date was not a date")
    if was_prose:
        flags = ["was prose"]
    if not rest.strip():
        rest = "(no text)"
        flags.append("no text")
    return f"- [{'x' if done else ' '}] ({owner}) {rest.strip()}{due}", ", ".join(flags) or None


def _owner(rest: str, me: frozenset[str]) -> tuple[str, str, list[str]]:
    """The owner of a line's remaining text, the text after it, and the guess made (if any)."""
    owner_match = _OWNER.match(rest)
    if owner_match is not None:
        return owner_match["owner"].strip(), rest[owner_match.end() :], []
    named = _NAMED.match(rest)
    if named is None:
        return "others", rest, ["owner not named"]
    name, text = str(named["name"]), str(named["text"])
    if name.casefold() in me:
        return "me", text, []
    return f"others — {name}", text, ["owner taken from the sentence"]


def migrate_action_items(layout: VaultLayout, say: Callable[[str], None]) -> None:
    """Rewrite the Action items section of every conversation in the vault, saying what was changed and what was guessed."""
    me = _owner_names()
    notes = 0
    lines = 0
    flagged: list[str] = []
    for path in _conversation_files(layout.vault_root):
        text = path.read_text(encoding="utf-8")
        changed, rewrites = _rewrite(text, me)
        if not rewrites:
            continue
        path.write_text(changed, encoding="utf-8")
        notes += 1
        lines += len(rewrites)
        ref = f"conversation/{path.stem}"
        flagged.extend(f"{ref}: {flag}: `{line.strip()}`" for line, flag in rewrites if flag is not None)
    if not notes:
        return
    say(
        f"normalised the Action items of {notes} conversation(s) into `- [ ] (owner) text`: {lines} line(s) rewritten, "
        f"{len(flagged)} flagged for the owner to look at (none was dropped)"
    )
    for sentence in flagged[:_NAMED_LINES]:
        say(sentence)
    if len(flagged) > _NAMED_LINES:
        say(f"... and {len(flagged) - _NAMED_LINES} more flagged line(s)")


def _owner_names() -> frozenset[str]:
    """The owner's names from ``A2KAY_MIGRATE_OWNER_NAMES`` (comma-separated), case-folded; none when unset."""
    return frozenset(n.strip().casefold() for n in os.environ.get("A2KAY_MIGRATE_OWNER_NAMES", "").split(",") if n.strip())


def _conversation_files(vault_root: Path) -> list[Path]:
    out: list[Path] = []
    for path in sorted(vault_root.rglob("*.md")):
        if any(part.startswith(".") for part in path.relative_to(vault_root).parts):
            continue
        try:
            head = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        front = _FRONT.match(head)
        if front is not None and _CONVERSATION.search(front["front"]):
            out.append(path)
    return out


def _rewrite(text: str, me: frozenset[str]) -> tuple[str, list[tuple[str, str | None]]]:
    """``text`` with the Action items section normalised, and each line that changed (the old line, its flag)."""
    lines = text.splitlines(keepends=True)
    start = _section_start(lines)
    if start is None:
        return text, []
    level = len(_HEADING.match(lines[start])["hashes"])  # type: ignore[index]  # _section_start matched this line
    rewrites: list[tuple[str, str | None]] = []
    fenced = False
    for i in range(start + 1, len(lines)):
        raw = lines[i]
        body = raw.rstrip("\r\n")
        ending = raw[len(body) :]
        if _FENCE.match(body):
            fenced = not fenced
            continue
        heading = _HEADING.match(body)
        if not fenced and heading is not None and len(heading["hashes"]) <= level:
            break
        if fenced or heading is not None:
            continue
        new, flag = normalise_line(body, me)
        if new != body:
            lines[i] = new + ending
            rewrites.append((body, flag))
    return "".join(lines), rewrites


def _section_start(lines: list[str]) -> int | None:
    fenced = False
    for i, raw in enumerate(lines):
        body = raw.rstrip("\r\n")
        if _FENCE.match(body):
            fenced = not fenced
            continue
        heading = _HEADING.match(body)
        if not fenced and heading is not None and heading["title"].strip().casefold() == "action items":
            return i
    return None
