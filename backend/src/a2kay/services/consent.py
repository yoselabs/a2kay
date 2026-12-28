"""What a verb call may see, and the owner's approval for restricted content (entity-sensitivity D6, D10).

A verb builds its :class:`~a2kay.core.sensitivity.Visibility` here, once, from the call in
progress and the ``sensitive`` opt-in it was sent:

- the CLI sees everything, and needs no opt-in;
- a job sees normal and cannot raise it — there is no human behind a job to ask;
- an MCP or UI call sees normal; ``private`` raises it on the agent's word (the reason is
  in the audit line); ``restricted`` asks the owner through MCP elicitation, and is refused
  when they decline or when the client cannot ask.

The elicitation is checked before it is sent: a client that did not declare the capability
gets ``consent_unavailable`` and no request. Never "trust the flag" instead.
"""

from __future__ import annotations

import logging
from collections.abc import Mapping
from typing import TYPE_CHECKING

from a2kay.core.calls.call_context import base_visibility, current_call, is_job
from a2kay.core.typed_errors import ConsentDeclinedError, ConsentLimitError, ConsentUnavailableError
from a2kay.wire.models import Sensitive

if TYPE_CHECKING:
    from collections.abc import Iterable

    from fastmcp.server.context import Context

    from a2kay.core.sensitivity import Visibility

_LOG = logging.getLogger(__name__)

#: What the owner picks from.
APPROVE, DENY = "approve", "deny"
#: The most times one call asks the owner (a batch read of restricted entities asks once per entity).
MAX_PROMPTS = 3
#: What a call says to a request after its first refusal, by that refusal's code.
_AGAIN = {
    "consent_declined": "consent_declined: the user did not approve; not asked again in this call",
    "consent_unavailable": "consent_unavailable: this client cannot ask the user to approve restricted content",
}


def opt_in(sensitive: Sensitive | Mapping[str, object] | None) -> Sensitive | None:
    """``sensitive`` as the model: a caller in process may pass the mapping the wire validates."""
    return Sensitive.model_validate(sensitive) if isinstance(sensitive, Mapping) else sensitive


async def visibility_for(sensitive: Sensitive | Mapping[str, object] | None) -> Visibility:
    """The visibility of the call in progress, raised by ``sensitive`` where it may be."""
    call = current_call()
    base = base_visibility(call)
    wanted = opt_in(sensitive)
    if wanted is None or call is None or is_job(call) or base.admits(wanted.level):
        return base
    if wanted.level == "private":
        call.exposure.agreed("agent")
        return base.raised("private")
    exposure = call.exposure
    if exposure.refused is not None:
        # The owner said no (or cannot be asked): the rest of the call is refused with it, unasked.
        raise exposure.refused(_AGAIN[exposure.refused.code])
    if exposure.asked >= MAX_PROMPTS:
        msg = f"consent_limit: the user was asked {MAX_PROMPTS} times in this call; not asking again"
        raise ConsentLimitError(msg, details={"asked": exposure.asked})
    exposure.asked += 1
    try:
        await _ask_owner(wanted)
    except ConsentDeclinedError:
        exposure.agreed("declined")
        exposure.refused = ConsentDeclinedError
        raise
    except ConsentUnavailableError:
        exposure.refused = ConsentUnavailableError
        raise
    exposure.agreed("user")
    return base.raised("restricted")


async def _ask_owner(wanted: Sensitive) -> None:
    """Ask the owner to approve, through the client; raise unless they do."""
    ctx = _session()
    if ctx is None or not _can_elicit(ctx):
        msg = "consent_unavailable: this client cannot ask the user to approve restricted content"
        raise ConsentUnavailableError(msg)
    message = f"An agent asks to see restricted content in your knowledge base.\nReason given: {wanted.reason}\nApprove this one call?"
    try:
        answer = await ctx.elicit(message, response_type=[APPROVE, DENY])
    except Exception as exc:
        _LOG.warning("elicitation failed: %s", type(exc).__name__)
        msg = "consent_unavailable: asking the user to approve failed"
        raise ConsentUnavailableError(msg) from exc
    if answer.action == "accept" and getattr(answer, "data", None) == APPROVE:
        return
    msg = "consent_declined: the user did not approve"
    raise ConsentDeclinedError(msg)


def _session() -> Context | None:
    """The live FastMCP request context, or None off an MCP request."""
    from fastmcp.server.context import _current_context  # noqa: PLC0415 — optional per-request

    return _current_context.get()


def _can_elicit(ctx: Context) -> bool:
    """Whether the client declared the elicitation capability when it connected."""
    try:
        params = ctx.session.client_params
    except Exception:  # noqa: BLE001 — no initialized session: nobody to ask
        return False
    return params is not None and params.capabilities.elicitation is not None


def note_exposed(rows: Iterable[tuple[str, str | None]]) -> None:
    """Record on the call each ``(ref, level)`` a response carries that is sensitive (audit v3)."""
    call = current_call()
    if call is None or not call.sensitivity:
        return
    for ref, level in rows:
        call.exposure.saw(ref, level)


__all__ = ["APPROVE", "DENY", "note_exposed", "opt_in", "visibility_for"]
