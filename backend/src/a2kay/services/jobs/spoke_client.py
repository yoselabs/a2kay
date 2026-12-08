"""Spoke client — the loopback ctx's transport.

A **synchronous** ``invoke(name, **kwargs)``
facade (v0.1 jobs are sync) over an async ``fastmcp.Client`` speaking MCP over
the internal loopback-TCP endpoint (:mod:`a2kay.transport.endpoint`). Presents exactly
the :class:`~a2kay.jobsdk.ctx.SpokeClient` Protocol :class:`LoopbackCtx`
depends on, so the transport swap is invisible behind the job ``ctx`` (Invariant
A).

Two wire facts it owns (both proven by the Phase-5 spike):

* **Alias mapping.** The router verbs bind by their MCP wire alias
  (``type``/``id``, from ``Field(alias=...)``); jobs use the Python-quirked
  ``type_``/``id_``. This maps the Python names onto the wire aliases on the way
  out — the only place that quirk is bridged.
* **Version handshake.** On connect it reads the serve process's advertised
  version and refuses on an incompatible major (:func:`check_version`) with a
  clear message — never a raw wire error. Same-process (Phase 5) the versions
  match and it is a no-op; the seam earns its keep under the Phase-8 bridge,
  where a job may reach an older owner.
"""

from __future__ import annotations

import asyncio
import contextlib
import dataclasses
import json
from importlib.metadata import PackageNotFoundError, version
from typing import TYPE_CHECKING, cast

from pydantic import BaseModel

from a2kay.core.typed_errors import error_for
from a2kay.transport import endpoint as mcp_endpoint
from a2kay.transport.spoke_auth import SPOKE_TOKEN_HEADER

if TYPE_CHECKING:
    from collections.abc import Coroutine

    from a2kay.transport.endpoint import Session, ToolResult

# Opening the MCP session (connect + ``initialize`` handshake) over the loopback
# spoke is sub-millisecond in the happy path. Under a burst of concurrent job
# dispatches, though, the mcp/anyio streamable-http ``__aenter__`` handshake can
# rarely wedge — the client's loop parks in ``select`` awaiting a reply that never
# arrives, and a job with no connect timeout hangs forever (it took down the whole
# test suite). A stalled handshake is unrecoverable on that loop, so we BOUND each
# attempt and RETRY on a fresh loop + client; a one-shot race clears on the retry.
_CONNECT_TIMEOUT_S = 10.0
_CONNECT_ATTEMPTS = 3

# Python-quirked identity params → their MCP wire alias. ``type``/``id``/``format``
# shadow builtins, so the routers name them ``type_``/``id_``/``format_`` and
# expose the bare alias on the wire; only ``type_``/``id_`` reach loopback verbs.
_ALIAS = {"type_": "type", "id_": "id", "format_": "format"}


class JobSpokeError(RuntimeError):
    """A spoke call failed and no typed error stands for it — the session would not open,
    or the server answered with a code this client does not know (a newer server).

    ``envelope`` is the error envelope the server sent, when it sent one.
    """

    def __init__(self, msg: str, *, envelope: dict[str, object] | None = None) -> None:
        super().__init__(msg)
        self.envelope = envelope


def rehydrate(envelope: dict[str, object]) -> BaseException:
    """The typed error an envelope v2 stands for, as the verb raised it in-process
    (:func:`~a2kay.core.typed_errors.error_for`), so a job branches on a spoke failure the way
    an in-process caller does (self-correcting-errors). An unknown code is a
    :class:`JobSpokeError` carrying the envelope.
    """
    found = error_for(envelope)
    if found is not None:
        return found
    code = str(envelope.get("code") or "")
    return JobSpokeError(str(envelope.get("message") or code or "spoke call failed"), envelope=envelope)


class JobVersionError(RuntimeError):
    """The serve process runs an a2kay major-incompatible with this job's client."""


def check_version(client_version: str, server_version: str | None) -> None:
    """Refuse a major-version-incompatible serve with a clear message.

    A missing ``server_version`` is tolerated (we only fail on a *known*
    incompatibility). Same major ⇒ compatible. This is the Invariant-A version
    handshake: a job written against a different a2kay fails here with a clear
    message, never a raw MCP/httpx traceback.
    """
    if server_version is None:
        return
    if client_version.split(".", maxsplit=1)[0] != server_version.split(".")[0]:
        msg = (
            f"this job runs under a2kay {client_version} but the serve process is "
            f"{server_version} (incompatible major version) — run the job under a "
            f"matching a2kay or upgrade the serve process."
        )
        raise JobVersionError(msg)


class SpokeClient:
    """Sync ``invoke`` over an async FastMCP client on the internal TCP endpoint.

    Lazily connects on first :meth:`invoke` (a job that never calls a verb pays
    nothing), keeping one MCP session open on a dedicated event loop for the
    client's lifetime. :meth:`close` tears the session + loop down.
    """

    def __init__(self, url: str, token: str) -> None:
        self._url = url
        self._token = token
        self._loop: asyncio.AbstractEventLoop | None = None
        self._client: Session | None = None

    def _run(self, coro: Coroutine[object, object, object]) -> object:
        loop = self._loop
        if loop is None:
            msg = "spoke client has no loop — _ensure() was not called or close() already ran"
            raise RuntimeError(msg)
        return loop.run_until_complete(coro)

    def _ensure(self) -> Session:
        if self._client is not None:
            return self._client
        last: BaseException | None = None
        for _ in range(_CONNECT_ATTEMPTS):
            loop = asyncio.new_event_loop()
            client = mcp_endpoint.connect(self._url, headers={SPOKE_TOKEN_HEADER: self._token})
            try:
                loop.run_until_complete(asyncio.wait_for(client.__aenter__(), _CONNECT_TIMEOUT_S))
            except BaseException as exc:  # noqa: BLE001 — a stalled handshake must not wedge the job; retry fresh
                last = exc
                # The half-open client/loop is unrecoverable — abandon both and retry clean.
                with contextlib.suppress(BaseException):
                    loop.close()
                continue
            self._loop = loop
            self._client = client
            check_version(_client_version(), _server_version(client))
            return self._client
        msg = (
            f"could not open the a2kay spoke session at {self._url} after "
            f"{_CONNECT_ATTEMPTS} attempts ({_CONNECT_TIMEOUT_S:g}s each): {last}"
        )
        raise JobSpokeError(msg)

    def invoke(self, name: str, /, **kwargs: object) -> object:
        """Call verb ``name`` over the spoke; return its decoded result (a dict/list).

        Maps ``type_``/``id_`` onto their wire aliases, then calls the tool. A
        verb-raised typed error is raised here as the same typed error (:func:`rehydrate`).
        """
        client = self._ensure()
        args = {_ALIAS.get(k, k): v for k, v in kwargs.items()}
        return self._run(self._call(client, name, args))

    @staticmethod
    async def _call(client: Session, name: str, args: dict[str, object]) -> object:
        result = await client.call_tool(name, args, raise_on_error=False)
        if result.is_error:
            structured = result.structured_content or {}
            envelope = structured.get("error")
            if isinstance(envelope, dict):
                raise rehydrate(cast("dict[str, object]", envelope))
            prose = getattr(result.content[0], "text", "") if result.content else f"spoke call {name!r} failed"
            raise JobSpokeError(prose)
        return _decode(result)

    def close(self) -> None:
        """Close the MCP session + dedicated loop (idempotent)."""
        if self._client is not None:
            try:
                self._run(self._client.__aexit__(None, None, None))
            finally:
                if self._loop is not None:
                    self._loop.close()
                self._client = None
                self._loop = None


def _decode(result: ToolResult) -> object:
    """The verb's JSON-native output, in the shape :func:`_rehydrate` expects.

    FastMCP exposes a call result two ways: ``data`` (deserialized to the natural
    Python object) and ``structured_content`` (the JSON dict). For a **model**
    return, ``data`` is a reconstructed pydantic object — not the ``dict``
    ``ctx``'s re-hydration needs — so use ``structured_content`` (the clean dict,
    ``{field: value}``). For a **list** return, ``structured_content`` wraps it as
    ``{"result": [...]}`` while ``data`` is the bare list — so prefer ``data``.
    A verb with an output schema (search) has ``data`` as a plain dataclass FastMCP builds, which
    is neither a ``dict`` nor a pydantic model: it too decodes to the dict.
    Net: return ``data`` unless it is a pydantic model or a dataclass, in which case the dict.
    """
    data = result.data
    structured = result.structured_content
    if dataclasses.is_dataclass(data) and not isinstance(data, type):
        # A verb whose output is a union (one model or a batch) comes back wrapped as {"result": {...}}
        # while `.data` is the model itself; a model with a field of its own named "result" is not wrapped.
        declared = {f.name for f in dataclasses.fields(data)}
        if isinstance(structured, dict) and set(structured) == {"result"} and "result" not in declared:
            return structured["result"]
        return structured
    if isinstance(data, BaseModel):
        return structured
    if data is None and structured is None:
        # A list verb has no output schema (the shelf's servers leave it out): FastMCP answers the array as one text block,
        # and nothing for an empty one. No verb the spoke serves returns None, so no content is the empty list.
        texts = [getattr(block, "text", "") for block in result.content]
        empty: list[object] = []
        return _json_or_text(texts[0]) if texts else empty
    return data


def _json_or_text(text: str) -> object:
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return text


def _client_version() -> str:
    """This job's a2kay version — from installed dist metadata, NOT ``import a2kay``.

    Importing the ``a2kay`` package here would pull ``a2kay.app`` (the composition
    root) into the routers' dependency cone (jobsdk→spoke_client), breaking the
    spine-isolation import contract. Reading dist metadata sidesteps that.
    """
    try:
        return version("a2kay")
    except PackageNotFoundError:  # pragma: no cover - always installed in practice
        return "0.0.0"


def _server_version(client: Session) -> str | None:
    """The serve process's advertised version, if the handshake carried one."""
    initialized = client.initialize_result
    return initialized.serverInfo.version if initialized is not None else None


__all__ = ["JobSpokeError", "JobVersionError", "SpokeClient", "check_version", "rehydrate"]
