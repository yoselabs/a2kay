"""The readable face of an archived session: the conversation entity's body.

Owner and agent text, one line per tool call, each with the byte offset of its line in the transcript. Tool results,
thinking and images are not here; the archive holds them. A very long session is cut at ``BODY_CHARS`` with a note, so the
body stays something a person and a search index can use; the cut never loses data, only the view of it.
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from a2kay.packs.agent_sessions.transcript import Transcript

BODY_CHARS = 200_000

_OPEN_BRACKET_RUN = re.compile(r"\[(?=\[)")


def quote_links(text: str) -> str:
    """Make link markup inert: every ``[`` that another ``[`` follows gets a space, so ``[[[x]]`` cannot leave a ``[[`` behind."""
    return _OPEN_BRACKET_RUN.sub("[ ", text).replace("](", "] (")


def render(transcript: Transcript, *, channel: str, locator: str, member: str) -> str:
    """The body for ``transcript``: ``locator`` is where the archive lives, ``member`` the file inside it the offsets index."""
    where = f"`{transcript.cwd}`" + (f" ({transcript.branch})" if transcript.branch else "") if transcript.cwd else ""
    lines = [
        f"> {channel} session `{transcript.session_id}` {where}".rstrip(),
        f"> Archive: {locator}. Offsets `@n` are bytes into `{member}` inside it.",
        "",
    ]
    size = sum(len(line) + 1 for line in lines)
    for index, turn in enumerate(transcript.turns):
        block = _block(turn.role, turn.offset, turn.text, turn.at)
        if size + len(block) > BODY_CHARS:
            lines.append(f"_{len(transcript.turns) - index} more turns are in the archive._")
            break
        lines.append(block)
        size += len(block) + 1
    return "\n".join(lines).rstrip() + "\n"


def _block(role: str, offset: int, text: str, at: str | None) -> str:
    # Quoted text is someone's words, not this vault's links: a wiki link would dangle and a link to a file is no edge.
    safe = quote_links(text)
    if role == "tool":
        return f"- `@{offset}` {safe}"
    label = "Owner" if role == "owner" else "Agent"
    stamp = f" {at}" if at and role == "owner" else ""
    return f"\n**{label}** `@{offset}`{stamp}\n{safe}\n"
