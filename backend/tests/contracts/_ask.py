from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass
from typing import TYPE_CHECKING

from fastmcp import Client
from mcp.types import TextContent

from tests._helpers import untsv
from tests.coldvault.manifest import ordered_refs

if TYPE_CHECKING:
    from fastmcp import FastMCP


@dataclass(frozen=True)
class Call:
    """One MCP call, as `questions.yml` writes it: a tool of the eight and its arguments."""

    tool: str
    args: dict[str, object]


@dataclass(frozen=True)
class Answer:
    """One response. `raw` is the text the client received; `error` is set when it failed."""

    raw: str
    error: str | None = None

    @property
    def ok(self) -> bool:
        return self.error is None

    @property
    def nbytes(self) -> int:
        return len(self.raw.encode())

    def data(self) -> object:
        return untsv(json.loads(self.raw))

    def rows(self) -> list[str]:
        return ordered_refs(self.data())

    def refs(self) -> list[str]:
        return list(dict.fromkeys(self.rows()))


def ask(server: FastMCP, call: Call) -> Answer:
    return asyncio.run(_call(server, call.tool, call.args))


async def _approve(_message: str, _type: object, _params: object, _ctx: object) -> dict[str, str]:
    return {"value": "approve"}


async def _call(server: FastMCP, name: str, args: dict[str, object]) -> Answer:
    async with Client(server, elicitation_handler=_approve) as client:
        result = await client.call_tool(name, args, raise_on_error=False)
    texts = [block.text for block in result.content if isinstance(block, TextContent)]
    raw = texts[0] if texts else json.dumps(result.structured_content)
    return Answer(raw=raw, error=raw if result.is_error else None)
