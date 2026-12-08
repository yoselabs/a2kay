"""The served MCP surface, as an agent meets it: the tool list and one seeded call per tool.

Shared by the wire-v2 contract tests (mcp-wire-v2 D12). Everything goes through an
in-memory ``fastmcp.Client``, so what is checked is what a client receives — the live
``list_tools()`` and the serialized results — never the router objects.
"""

from __future__ import annotations

import asyncio
import json
from typing import TYPE_CHECKING

from fastmcp import Client

from a2kay.mcp.server import fastmcp_server_from_components
from tests._helpers import as_str, dig, structured
from tests._vault import init_and_build

if TYPE_CHECKING:
    from pathlib import Path

    from a2kay.app import Components

#: The eight agent-facing tools (mcp-surface).
TOOLS = frozenset({"intro", "find", "read", "create", "update", "delete", "attachment", "feedback"})


def components(tmp_path: Path) -> Components:
    return init_and_build("kay-demo", vault_root=tmp_path / "vault", config_root=tmp_path / "config")


def tool_list(c: Components, *, same_host: bool = True) -> list[dict[str, object]]:
    """``list_tools()`` as JSON-ready dicts, unset members left out (as a client sees them)."""

    async def _list() -> list[dict[str, object]]:
        async with Client(fastmcp_server_from_components(c, same_host=same_host)) as client:
            return [t.model_dump(mode="json", exclude_none=True) for t in await client.list_tools()]

    return asyncio.run(_list())


def compact(data: object) -> str:
    return json.dumps(data, separators=(",", ":"), ensure_ascii=False, sort_keys=True)


def seeded_calls(c: Components, tmp_path: Path) -> dict[str, dict[str, object]]:
    """One successful call of each tool on a seeded vault, by tool: its structured result."""
    attached = tmp_path / "notes.txt"
    attached.write_text("Robin Vale's notes on the Acme rollout.\n", encoding="utf-8")

    async def _calls() -> dict[str, dict[str, object]]:
        out: dict[str, dict[str, object]] = {}
        async with Client(fastmcp_server_from_components(c)) as client:

            async def call(name: str, args: dict[str, object]) -> dict[str, object]:
                result = await client.call_tool(name, args)
                return structured(result)

            created = await call("create", {"type": "project", "body": "Notes.\n", "title": "Acme Rollout", "fields": {"status": "active"}})
            ref = as_str(created["ref"])
            await call("create", {"type": "person", "title": "Ada Quill", "id": "ada-quill"})
            decider = {"decided_by": "person/ada-quill", "source_lost": "fixture"}
            await call(
                "create",
                {"type": "decision", "title": "Use DuckDB", "parent": ref, "fields": decider, "body": "Per [[" + ref + "|Acme]]."},
            )
            out["create"] = created
            read = await call("read", {"ref": ref})
            out["read"] = read
            out["update"] = await call(
                "update",
                {"ref": ref, "version": dig(read, "meta", "version"), "body": "Rollout plan.", "attach": {"local_file": str(attached)}},
            )
            out["attachment"] = await call("attachment", {"ref": ref})
            out["find"] = await call("find", {"text": "DuckDB"})
            out["find_facet"] = await call("find", {"type": "decision", "counts": ["status"]})
            out["intro"] = await call("intro", {})
            out["intro_kind"] = await call("intro", {"kinds": ["project"]})
            out["feedback"] = await call("feedback", {"situation": "reading a project", "friction": "none"})
            scratch = await call("create", {"type": "decision", "body": "Notes.\n", "title": "Scratch", "parent": ref, "fields": decider})
            out["delete"] = await call("delete", {"ref": scratch["ref"]})
        return out

    return asyncio.run(_calls())


__all__ = ["TOOLS", "compact", "components", "seeded_calls", "tool_list"]
