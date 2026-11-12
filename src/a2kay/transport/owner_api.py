"""The owner API: one local HTTP/JSON surface over the read verbs (ADR 0078).

The owner's web UI reads the vault through ``POST /api/<verb>``: the body is the verb's arguments
as a JSON object, the reply is the verb's own structured result, byte for byte what an agent's
tool call returns. The verbs are the ``api`` surface's **read** verbs, by their spoke names
(``entity_read``, ``graph_query``); a verb that writes is not on this surface, so it answers 404
exactly as an unknown name does. It takes no token (ADR 0078); a page from elsewhere is refused by
:class:`~a2kay.transport.browser_guard.BrowserGuard` in front of it, and who may reach the port at
all is the deployment's call, local only or behind the operator's own reverse proxy.

It reads at normal visibility: the ``sensitive`` opt-in (ADR 0077) is dropped from the call, from
each of ``refs`` and from each of ``queries``, since consent grants ``private`` to any caller with
no prompt and the UI never asks for it (a2kay-qh19).

The call goes through the spoke server's own tool machinery (:func:`call`), so argument
validation, wire aliases and error shapes are the ones every other surface has: there is no
second read path.
"""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable, Collection, MutableMapping

    type Scope = MutableMapping[str, Any]
    type Message = MutableMapping[str, Any]
    type Receive = Callable[[], Awaitable[Message]]
    type Send = Callable[[Message], Awaitable[None]]
    type ASGIApp = Callable[[Scope, Receive, Send], Awaitable[None]]

#: Where the surface lives on the server's port.
API_PREFIX = "/api/"
#: A body larger than this is refused: a read's arguments are a few hundred bytes.
MAX_BODY = 1_000_000

type Call = Callable[[str, dict[str, Any]], Awaitable[tuple[bool, Any]]]
"""Run a verb by spoke name: ``(is_error, structured result or error envelope)``."""


class OwnerApi:
    """ASGI wrapper answering ``/api/<verb>``; every other request goes to ``app``."""

    def __init__(self, app: ASGIApp, call: Call, reads: Collection[str]) -> None:
        self._app = app
        self._call = call
        self._reads = frozenset(reads)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or not scope["path"].startswith(API_PREFIX):
            await self._app(scope, receive, send)
            return
        verb: str = str(scope["path"]).removeprefix(API_PREFIX)
        if verb not in self._reads:
            await _reply(send, 404, {"error": {"code": "unknown_verb", "message": f"{verb!r} is not a verb on this API"}})
        elif scope["method"] != "POST":
            await _reply(send, 405, {"error": {"code": "method_not_allowed", "message": "POST the arguments as a JSON object"}})
        else:
            await self._answer(verb, receive, send)

    async def _answer(self, verb: str, receive: Receive, send: Send) -> None:
        arguments = _object(await _body(receive))
        if arguments is None:
            await _reply(send, 400, {"error": {"code": "bad_body", "message": "the body must be a JSON object of the verb's arguments"}})
            return
        failed, result = await self._call(verb, _normal_visibility(arguments))
        await _reply(send, 400 if failed else 200, result)


#: Where a call carries the ``sensitive`` opt-in: the call's own arguments, and each object in these lists.
_BATCHES = ("refs", "queries")


def _normal_visibility(arguments: dict[str, Any]) -> dict[str, Any]:
    """``arguments`` without the ``sensitive`` opt-in, at each place a verb reads it. Only there:
    a ``where`` filter on a field named ``sensitive`` is the caller's own query and stays."""
    kept = {name: value for name, value in arguments.items() if name != "sensitive"}
    for batch in _BATCHES:
        items = kept.get(batch)
        if isinstance(items, list):
            kept[batch] = [{k: v for k, v in item.items() if k != "sensitive"} if isinstance(item, dict) else item for item in items]
    return kept


async def _body(receive: Receive) -> bytes:
    chunks: list[bytes] = []
    size = 0
    while True:
        message = await receive()
        chunk = message.get("body", b"")
        size += len(chunk)
        if size > MAX_BODY:
            return b"x" * (MAX_BODY + 1)  # refused as not JSON below
        chunks.append(chunk)
        if not message.get("more_body", False):
            return b"".join(chunks)


def _object(raw: bytes) -> dict[str, Any] | None:
    if len(raw) > MAX_BODY:
        return None
    try:
        value = json.loads(raw or b"{}")
    except ValueError:
        return None
    return value if isinstance(value, dict) else None


async def _reply(send: Send, status: int, payload: Any) -> None:
    body = json.dumps(payload, ensure_ascii=False).encode()
    headers = [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode()), (b"cache-control", b"no-store")]
    await send({"type": "http.response.start", "status": status, "headers": headers})
    await send({"type": "http.response.body", "body": body})


__all__ = ["API_PREFIX", "MAX_BODY", "Call", "OwnerApi"]
