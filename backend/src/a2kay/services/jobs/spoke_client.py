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

_CONNECT_TIMEOUT_S = 10.0
_CONNECT_ATTEMPTS = 3

_ALIAS = {"type_": "type", "id_": "id", "format_": "format"}


class JobSpokeError(RuntimeError):
    def __init__(self, msg: str, *, envelope: dict[str, object] | None = None) -> None:
        super().__init__(msg)
        self.envelope = envelope


def rehydrate(envelope: dict[str, object]) -> BaseException:
    found = error_for(envelope)
    if found is not None:
        return found
    code = str(envelope.get("code") or "")
    return JobSpokeError(str(envelope.get("message") or code or "spoke call failed"), envelope=envelope)


class JobVersionError(RuntimeError):
    pass


def check_version(client_version: str, server_version: str | None) -> None:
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
            except BaseException as exc:  # noqa: BLE001
                last = exc
                with contextlib.suppress(BaseException):
                    loop.close()
                continue
            self._loop = loop
            self._client = client
            check_version(_client_version(), _server_version(client))
            return self._client
        msg = (
            f"could not open the a2kay spoke session at {self._url} after "
            f"{_CONNECT_ATTEMPTS} attempts ({_CONNECT_TIMEOUT_S:g}s each): {str(last) or type(last).__name__}"
        )
        raise JobSpokeError(msg)

    def invoke(self, name: str, /, **kwargs: object) -> object:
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
        if self._client is not None:
            try:
                self._run(self._client.__aexit__(None, None, None))
            finally:
                if self._loop is not None:
                    self._loop.close()
                self._client = None
                self._loop = None


def _decode(result: ToolResult) -> object:
    data = result.data
    structured = result.structured_content
    if dataclasses.is_dataclass(data) and not isinstance(data, type):
        declared = {f.name for f in dataclasses.fields(data)}
        if isinstance(structured, dict) and set(structured) == {"result"} and "result" not in declared:
            return structured["result"]
        return structured
    if isinstance(data, BaseModel):
        return structured
    if data is None and structured is None:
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
    try:
        return version("a2kay")
    except PackageNotFoundError:  # pragma: no cover
        return "0.0.0"


def _server_version(client: Session) -> str | None:
    initialized = client.initialize_result
    return initialized.serverInfo.version if initialized is not None else None


__all__ = ["JobSpokeError", "JobVersionError", "SpokeClient", "check_version", "rehydrate"]
