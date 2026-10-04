"""Make exactly one MCP call over the in-memory fastmcp Client; return what came back.

The contract layer tests the wire (serialization, error envelope), not router objects,
so every call goes through `fastmcp.Client(fastmcp_server_from_components(c))`.
"""

from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from fastmcp import Client
from mcp.types import TextContent

from tests.coldvault.manifest import ordered_refs
from tests.contracts._legacy import UnexpressibleError, translate

if TYPE_CHECKING:
    from fastmcp import FastMCP


@dataclass(frozen=True)
class Call:
    """One call in mcp-wire-v2 vocabulary, as `questions.yml` writes it."""

    tool: str
    args: dict[str, Any]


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

    def data(self) -> Any:
        return json.loads(self.raw)

    def rows(self) -> list[str]:
        """Refs in response order, one per row (a chunk-level hit counts each time)."""
        return ordered_refs(self.data())

    def refs(self) -> list[str]:
        """Distinct refs in response order."""
        return list(dict.fromkeys(self.rows()))


def ask(server: FastMCP, call: Call) -> Answer:
    """Translate `call` to today's tool and make that one call."""
    try:
        name, args = translate(call.tool, call.args)
    except UnexpressibleError as exc:
        return Answer(raw="", error=f"today's surface cannot express this call: {exc}")
    return asyncio.run(_call(server, name, args))


async def _call(server: FastMCP, name: str, args: dict[str, Any]) -> Answer:
    async with Client(server) as client:
        result = await client.call_tool(name, args, raise_on_error=False)
    texts = [block.text for block in result.content if isinstance(block, TextContent)]
    raw = texts[0] if texts else json.dumps(result.structured_content)
    return Answer(raw=raw, error=raw if result.is_error else None)
