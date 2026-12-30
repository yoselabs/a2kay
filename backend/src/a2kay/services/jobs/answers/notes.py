from __future__ import annotations

from typing import TYPE_CHECKING

from a2kay.core.error_root import A2KayError

if TYPE_CHECKING:
    from a2kay.services.jobs.failure_asks import AskContext

_PREFIX = "Your answer could not be applied: "
REFUSED_ANSWER = "the operation was refused; the ask is kept for retry"


def note_unapplied_answer(ctx: AskContext, ref: str, reason: str) -> None:
    try:
        ask = ctx.read(ref=ref, section="*")
        body = _noted_body(ask.body, reason)
        if body is not None:
            ctx.update(ref=ask.ref, version=ask.meta.version, body=body)
    except A2KayError:
        return


def _noted_body(original: str, reason: str) -> str | None:
    note = f"{_PREFIX}{reason}."
    lines = original.splitlines(keepends=True)
    if any(line.rstrip("\r\n") == note for line in lines):
        return None
    body: list[str] = []
    replaced = False
    for line in lines:
        if line.startswith(_PREFIX):
            if not replaced:
                body.append(note + ("\n" if line.endswith("\n") else ""))
                replaced = True
        else:
            body.append(line)
    if not replaced:
        body.append(("\n" if original and not original.endswith("\n") else "") + note + "\n")
    return "".join(body)
