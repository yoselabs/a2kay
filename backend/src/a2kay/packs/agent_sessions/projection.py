from __future__ import annotations

import re
from typing import TYPE_CHECKING

from a2kay.packs.agent_sessions.transcript import clip

if TYPE_CHECKING:
    from a2kay.packs.agent_sessions.transcript import Transcript, Turn

PROJECTION_VERSION = "p2"
STUB_CHARS = 1_500

_OPEN_BRACKET_RUN = re.compile(r"\[(?=\[)")


def quote_links(text: str) -> str:
    return _OPEN_BRACKET_RUN.sub("[ ", text).replace("](", "] (")


def first_typed(transcript: Transcript) -> Turn | None:
    return next((t for t in transcript.turns if t.role == "owner" and not t.text.lstrip().startswith("<system-reminder>")), None)


def render(transcript: Transcript, *, channel: str, locator: str, member: str) -> str:
    where = f"`{transcript.cwd}`" + (f" ({transcript.branch})" if transcript.branch else "") if transcript.cwd else ""
    lines = [
        f"> {channel} session `{transcript.session_id}` {where}".rstrip(),
        f"> Archive: {locator}. Offsets `@n` are bytes into `{member}` inside it.",
        "",
    ]
    turns = transcript.turns
    first = first_typed(transcript)
    start = turns.index(first) if first else len(turns)
    replies = [t for t in turns[start:] if t.role == "agent"]
    head = [t for t in (first, replies[0] if replies else None) if t is not None]
    last = replies[-1] if len(replies) > 1 else None
    lines.extend(_block(t) for t in head)
    hidden = len(turns) - len(head) - (last is not None)
    if hidden:
        lines.append(f"\n\u2026\n_{len(turns)} turns are in the archive._")
    if last is not None:
        lines.append(_block(last))
    return "\n".join(lines).rstrip() + "\n"


def _block(turn: Turn) -> str:
    safe = quote_links(clip(turn.text, STUB_CHARS))
    label = "Owner" if turn.role == "owner" else "Agent"
    stamp = f" {turn.at}" if turn.at and turn.role == "owner" else ""
    return f"\n**{label}** `@{turn.offset}`{stamp}\n{safe}\n"
