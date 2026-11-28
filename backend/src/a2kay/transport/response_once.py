"""Answer an HTTP request once: swallow what the MCP SDK does after its reply went out.

The SDK's streamable-HTTP transport answers a POST that carries a notification with ``202``
*first* and only then hands the message to the session's reader. When the session ends in
between (a client that opens a session, sends ``notifications/initialized`` and closes it
at once, as the owner daemon's health probe does on every poll), the hand-over raises
``ClosedResourceError``. The SDK's handler catches that and sends a ``500`` on top of the
reply that is already out, so uvicorn logs ``Unexpected ASGI message 'http.response.start'
sent, after response already completed`` with a full traceback, and the handler's last line
raises the same ``ClosedResourceError`` again.

The client already has its ``202``; nothing is wrong. This wrapper drops the second
response and the closed-stream error that follows it, only once the first response has gone
out. A request that got no response yet, and any other error, passes through untouched.
(A request for a session that is already unknown or terminated never gets here: the SDK
answers it ``404`` before touching the stream, and the client re-initialises.)
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable, MutableMapping

    type Scope = MutableMapping[str, Any]
    type Message = MutableMapping[str, Any]
    type Receive = Callable[[], Awaitable[Message]]
    type Send = Callable[[Message], Awaitable[None]]
    type ASGIApp = Callable[[Scope, Receive, Send], Awaitable[None]]

_STREAM_CLOSED = "ClosedResourceError"


class ResponseOnceMiddleware:
    """ASGI wrapper: a request is answered once; a late second answer is dropped."""

    def __init__(self, app: ASGIApp) -> None:
        self._app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self._app(scope, receive, send)
            return

        started = False
        dropping = False

        async def once(message: Message) -> None:
            nonlocal started, dropping
            if message["type"] == "http.response.start":
                if started:
                    dropping = True  # a second response: the first one is already out
                    return
                started = True
            elif dropping:
                return  # the body of the dropped second response
            await send(message)

        try:
            await self._app(scope, receive, once)
        except Exception as exc:
            if not (started and type(exc).__name__ == _STREAM_CLOSED):
                raise


__all__ = ["ResponseOnceMiddleware"]
