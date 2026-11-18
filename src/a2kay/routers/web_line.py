"""The web link a write's result states for each entity it names, for the caller who made the call (a2kay-x7av, ADR 0089).

An agent does not call ``intro`` before it writes, and one handed a template (``[{ref}](<base>/e/{ref})``) filled it in for the first
entity and left the rest bare in two of three probes; one handed the finished ``[type/id](<base>/e/type/id)`` copied it every
time. So each written entity's result carries ``link``, ready to paste. Only the outermost verb of a call stamps: a batch or a
split that calls ``create`` for each part is stamped once, over everything it returns.
"""

from __future__ import annotations

import functools
from contextvars import ContextVar
from typing import Any

from a2kay.core.call_context import current_call

_INSIDE: ContextVar[bool] = ContextVar("a2kay_web_line_inside", default=False)


def web_link(base: str, ref: str) -> str:
    """``[ref](<base>/e/ref)``: a markdown link, labelled by the ref it opens."""
    return f"[{ref}]({base}/e/{ref})"


def _stamp(result: Any, base: str) -> None:
    """Set ``link`` on ``result`` if it is a written entity, and on each entry of a batch's ``results``."""
    ref = getattr(result, "ref", None)
    if hasattr(result, "link") and isinstance(ref, str):
        result.link = web_link(base, ref)
    for item in getattr(result, "results", None) or []:
        _stamp(item, base)


def stamps_web_line(verb: Any) -> Any:
    """Decorate an async verb whose result names written entities: give each its ``link``, on the outermost call only."""

    @functools.wraps(verb)
    async def _stamped(*args: Any, **kwargs: Any) -> Any:
        outermost = not _INSIDE.get()
        token = _INSIDE.set(True)
        try:
            result: Any = await verb(*args, **kwargs)
        finally:
            _INSIDE.reset(token)
        call = current_call()
        if outermost and call is not None and call.web_base is not None:
            _stamp(result, call.web_base)
        return result

    return _stamped


__all__ = ["stamps_web_line", "web_link"]
