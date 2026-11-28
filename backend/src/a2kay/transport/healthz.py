"""``/healthz`` from the first second: the gate in front of a server that is still booting.

The agent surface does not exist until the vault is open, and a deployment may first have
to clone the vault or pull models. :class:`ReadinessGate` is the ASGI app uvicorn runs from
the start: it answers ``/healthz`` itself, without the token (it says only what the server
waits for), and hands every other request to the app the boot publishes, ``503`` until it
does. The boot runs as a task the gate's lifespan starts and, at shutdown, cancels: it owns
the inner app's lifespan, so the services stop before uvicorn's own shutdown completes.

A boot that raises refuses the start: the reason goes to the readiness (and so to
``/healthz`` and the log), the exception is kept for the caller, and ``on_failure`` is told
so it can stop the server.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable, MutableMapping

    from a2kay.transport.readiness import Readiness

    type Scope = MutableMapping[str, Any]
    type Message = MutableMapping[str, Any]
    type Receive = Callable[[], Awaitable[Message]]
    type Send = Callable[[Message], Awaitable[None]]
    type ASGIApp = Callable[[Scope, Receive, Send], Awaitable[None]]
    #: The boot: given ``publish``, it opens the server, publishes its app and runs until cancelled.
    type Boot = Callable[[Callable[[ASGIApp], None]], Awaitable[None]]

HEALTHZ_PATH = "/healthz"


def healthz_body(
    readiness: Readiness, version: str, details: Callable[[], dict[str, object]] | None = None
) -> tuple[int, dict[str, object]]:
    """The status and JSON ``/healthz`` answers: 200 when ready, else 503 naming the stage.

    ``details`` adds what the host knows and the gate does not (the rerank warm-up, which runs after ready)."""
    stage = readiness.current()
    ready = stage.name == "ready"
    return (200 if ready else 503), {"ready": ready, **stage.to_json(), **(details() if details else {}), "version": version}


class ReadinessGate:
    """ASGI app: ``/healthz`` always, the published app once there is one, ``503`` before."""

    def __init__(
        self,
        readiness: Readiness,
        boot: Boot,
        *,
        version: str,
        on_failure: Callable[[BaseException], None],
        details: Callable[[], dict[str, object]] | None = None,
    ) -> None:
        self._readiness = readiness
        self._details = details
        self._boot = boot
        self._version = version
        self._on_failure = on_failure
        self._app: ASGIApp | None = None
        self._task: asyncio.Task[None] | None = None
        #: What refused the start, for the caller to raise once the server stopped.
        self.failure: BaseException | None = None

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "lifespan":
            await self._lifespan(receive, send)
        elif scope["type"] == "http" and scope["path"] == HEALTHZ_PATH:
            await self._answer(send, *healthz_body(self._readiness, self._version, self._details))
        elif self._app is not None:
            await self._app(scope, receive, send)
        elif scope["type"] == "http":
            await self._answer(send, *healthz_body(self._readiness, self._version, self._details))
        else:
            await send({"type": "websocket.close", "code": 1013})  # try again later

    def _publish(self, app: ASGIApp) -> None:
        self._app = app

    async def _run_boot(self) -> None:
        try:
            await self._boot(self._publish)
        except asyncio.CancelledError:
            raise
        except BaseException as exc:  # noqa: BLE001 — every failure refuses the start, and the caller re-raises it
            self.failure = exc
            self._readiness.refuse(str(exc) or type(exc).__name__)
            self._on_failure(exc)

    async def _lifespan(self, receive: Receive, send: Send) -> None:
        while True:
            message = await receive()
            if message["type"] == "lifespan.startup":
                self._task = asyncio.create_task(self._run_boot())
                await send({"type": "lifespan.startup.complete"})
            elif message["type"] == "lifespan.shutdown":
                if self._task is not None:
                    _ = self._task.cancel()
                    with contextlib.suppress(asyncio.CancelledError):
                        await self._task
                self._app = None
                await send({"type": "lifespan.shutdown.complete"})
                return

    @staticmethod
    async def _answer(send: Send, status: int, body: dict[str, object]) -> None:
        payload = json.dumps(body).encode()
        headers = [(b"content-type", b"application/json"), (b"content-length", str(len(payload)).encode())]
        if status != 200:
            headers.append((b"retry-after", b"1"))
        await send({"type": "http.response.start", "status": status, "headers": headers})
        await send({"type": "http.response.body", "body": payload})


__all__ = ["HEALTHZ_PATH", "ReadinessGate", "healthz_body"]
