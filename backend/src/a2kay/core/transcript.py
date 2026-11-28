"""A conversation's inline transcript (ADR 0065): one text attachment named ``{id}.transcript.md``.

Pure rules, no store: the name, the check that a sent text is something, the bytes it is kept as.
Each line is expected to carry its time of day; the format is not enforced. A new text replaces the old.
"""

from __future__ import annotations

from lean_wire import is_empty

from a2kay.core.typed_errors import InvalidArgumentError

#: The kind that holds a transcript.
KIND = "conversation"
#: The attachment role a transcript has.
ROLE = "transcript"


def name_of(entity_id: str) -> str:
    """The attachment a conversation's transcript is kept in."""
    return f"{entity_id}.transcript.md"


def text_of(value: str | None, *, argument: str) -> str | None:
    """``value`` as sent: absent (``None`` or ``""``) is ``None``, once, here; text of only blanks is refused."""
    if value is None or is_empty(value):
        return None
    if not value.strip():
        msg = f"invalid_argument: {argument} holds no text; send the lines to keep, each with its time of day"
        raise InvalidArgumentError(msg, details={"argument": argument})
    return value


def refuse_other_kind(kind: str, text: str | None, *, argument: str) -> None:
    """Only a conversation keeps a transcript: ``text`` sent to another kind is refused."""
    if text is not None and kind != KIND:
        msg = f"invalid_argument: {argument} is for a conversation, not a {kind}"
        hint = "a file of another kind goes in with `attach`"
        raise InvalidArgumentError(msg, hint=hint, details={"argument": argument, "kind": kind})


def stored(text: str) -> bytes:
    """The bytes a transcript is kept as: its text, ending in a newline."""
    return f"{text.rstrip()}\n".encode()


def size_of(text: str) -> str:
    """``text``'s length as a refusal states it: lines and characters, ``3 lines (120 characters)``."""
    lines = len(text.strip().splitlines())
    return f"{lines} line{'' if lines == 1 else 's'} ({len(text)} character{'' if len(text) == 1 else 's'})"
