"""The web link template a write's result states for the caller who made it (a2kay-x7av, ADR 0089).

An agent does not call ``intro`` before it writes, so the template that makes ``doc/xyz`` clickable rides on the result of the
write that just named it: ``cite_as``, ``[{ref}](<base>/e/{ref})``, once for the whole call whether it wrote one entity or fifty. Only the
outermost verb of a call says it: a batch or a split that calls ``create`` for each part leaves its parts without.
"""

from __future__ import annotations

import functools
from contextvars import ContextVar
from typing import Any

from a2kay.core.call_context import current_call

_INSIDE: ContextVar[bool] = ContextVar("a2kay_web_line_inside", default=False)


def cite_template(base: str | None) -> str | None:
    """``[{ref}](<base>/e/{ref})``, a markdown link an agent fills with a ref, or ``None`` where there is no base."""
    return None if base is None else f"[{{ref}}]({base}/e/{{ref}})"


def stamps_web_line(verb: Any) -> Any:
    """Decorate an async verb whose result has a ``cite_as`` member: set it, once, on the result of the outermost call."""

    @functools.wraps(verb)
    async def _stamped(*args: Any, **kwargs: Any) -> Any:
        outermost = not _INSIDE.get()
        token = _INSIDE.set(True)
        try:
            result: Any = await verb(*args, **kwargs)
        finally:
            _INSIDE.reset(token)
        call = current_call()
        if outermost and call is not None and hasattr(result, "cite_as"):
            result.cite_as = cite_template(call.web_base)
        return result

    return _stamped


__all__ = ["cite_template", "stamps_web_line"]
