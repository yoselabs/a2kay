"""The readable face of an archived session: the conversation entity's body.

A stub, not a transcript: the owner's first typed message, the agent's first text reply and its last text message, each
with the byte offset of its line in the transcript, and the archive locator for everything between. A body is chunked and
embedded, and a growing session would re-embed on every update, so the vault copy only finds and points; the archive keeps
the whole conversation. Plain text cut from the transcript: no summary, no model call.
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

from a2kay.packs.agent_sessions.transcript import clip

if TYPE_CHECKING:
    from a2kay.packs.agent_sessions.transcript import Transcript, Turn

#: Bump when the body's shape changes: the importer folds it into its ledger key, so every conversation is rewritten once.
PROJECTION_VERSION = "p2"
STUB_CHARS = 1_500  # one shown message, cut here

_OPEN_BRACKET_RUN = re.compile(r"\[(?=\[)")


def quote_links(text: str) -> str:
    """Make link markup inert: every ``[`` that another ``[`` follows gets a space, so ``[[[x]]`` cannot leave a ``[[`` behind."""
    return _OPEN_BRACKET_RUN.sub("[ ", text).replace("](", "] (")


def first_typed(transcript: Transcript) -> Turn | None:
    """The owner's first typed turn: injected hook text (a ``<system-reminder>``) is not typed."""
    return next((t for t in transcript.turns if t.role == "owner" and not t.text.lstrip().startswith("<system-reminder>")), None)


def render(transcript: Transcript, *, channel: str, locator: str, member: str) -> str:
    """The body for ``transcript``: ``locator`` is where the archive lives, ``member`` the file inside it the offsets index."""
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
    # Quoted text is someone's words, not this vault's links: a wiki link would dangle and a link to a file is no edge.
    safe = quote_links(clip(turn.text, STUB_CHARS))
    label = "Owner" if turn.role == "owner" else "Agent"
    stamp = f" {turn.at}" if turn.at and turn.role == "owner" else ""
    return f"\n**{label}** `@{turn.offset}`{stamp}\n{safe}\n"
