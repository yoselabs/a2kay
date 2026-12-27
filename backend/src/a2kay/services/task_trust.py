"""Who may move a task's status (ADR 0075, amended 2026-11-25).

A job files a task as ``proposed`` and never moves it. An agent does not move a ``proposed`` task
either, until the owner has decided: the owner's words, relayed from chat, travel as ``owner_said``.
MCP does not authenticate that utterance (ADR 0075, decision 6); the rule keeps a sentence inside
a record from starting an agent, because the sentence has to be in the call's own argument.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from a2kay.core.calls.call_context import CLI_PRINCIPAL, is_job
from a2kay.core.typed_errors import TrustRaiseError

if TYPE_CHECKING:
    from collections.abc import Mapping

    from a2kay.core.calls.call_context import Call

KIND = "task"
PROPOSED = "proposed"


def filed_by_job(call: Call | None, kind: str, sent: Mapping[str, object], said: Mapping[str, object]) -> dict[str, object]:
    """``sent`` for a create: a job's task is ``proposed`` whether or not it said so; another status is refused."""
    if kind != KIND or not is_job(call):
        return dict(sent)
    if said.get("status", PROPOSED) != PROPOSED:
        msg = f"trust_raise: a job files a task as {PROPOSED}, not {said['status']}; only the owner moves a task on"
        raise TrustRaiseError(msg, details={"status": said["status"]})
    return {**sent, "status": PROPOSED}


def refuse_undecided_move(
    call: Call | None, ref: str, held: Mapping[str, object], changed: Mapping[str, object], owner_said: str | None
) -> None:
    """Refuse a status change nobody decided: a job's, or an agent's on a ``proposed`` task without the owner's words."""
    if not ref.startswith(f"{KIND}/") or "status" not in changed or call is None or call.principal == CLI_PRINCIPAL:
        return
    if is_job(call):
        if changed["status"] != PROPOSED:
            msg = f"trust_raise: a job cannot move {ref} to {changed['status']}; only the owner moves a task out of {PROPOSED}"
            raise TrustRaiseError(msg, details={"ref": ref})
        return
    if held.get("status") == PROPOSED and not (owner_said and owner_said.strip()):
        msg = f"trust_raise: {ref} is {PROPOSED}; the owner has not decided, so an agent does not change its status"
        hint = "ask the owner; once they decide in chat, send their words as `owner_said`; meanwhile prepare inside the project only"
        raise TrustRaiseError(msg, hint=hint, details={"ref": ref})
