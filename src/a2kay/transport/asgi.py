"""The four ASGI type aliases a2kay's middlewares are written against.

Both a2kay middlewares — the agent-surface token gate (:mod:`a2kay.transport.server_token`) and
the spoke's lease gate (:mod:`a2kay.transport.spoke_auth`) — declared these privately and
identically, and their tests declared a third, looser spelling that happened to pass.
One definition: the middlewares agree by construction, and a test double is checked
against the same shape the real app is.

Deliberately structural rather than imported from starlette: a2kay's middlewares are
plain ASGI callables and depend on no framework to be one.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable, MutableMapping

Scope = MutableMapping[str, object]
Receive = Callable[[], Awaitable[MutableMapping[str, object]]]
Send = Callable[[MutableMapping[str, object]], Awaitable[None]]
ASGIApp = Callable[[Scope, Receive, Send], Awaitable[None]]

__all__ = ["ASGIApp", "Receive", "Scope", "Send"]
