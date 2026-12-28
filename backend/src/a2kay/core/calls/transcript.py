from __future__ import annotations

from lean_wire import is_empty

from a2kay.core.typed_errors import InvalidArgumentError

KIND = "conversation"
ROLE = "transcript"


def name_of(entity_id: str) -> str:
    return f"{entity_id}.transcript.md"


def text_of(value: str | None, *, argument: str) -> str | None:
    if value is None or is_empty(value):
        return None
    if not value.strip():
        msg = f"invalid_argument: {argument} holds no text; send the lines to keep, each with its time of day"
        raise InvalidArgumentError(msg, details={"argument": argument})
    return value


def refuse_other_kind(kind: str, text: str | None, *, argument: str) -> None:
    if text is not None and kind != KIND:
        msg = f"invalid_argument: {argument} is for a conversation, not a {kind}"
        hint = "a file of another kind goes in with `attach`"
        raise InvalidArgumentError(msg, hint=hint, details={"argument": argument, "kind": kind})


def stored(text: str) -> bytes:
    return f"{text.rstrip()}\n".encode()


def size_of(text: str) -> str:
    lines = len(text.strip().splitlines())
    return f"{lines} line{'' if lines == 1 else 's'} ({len(text)} character{'' if len(text) == 1 else 's'})"
