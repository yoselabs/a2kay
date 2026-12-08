"""An error's text carries its hint and details, not only its message (error-text-details).

Claude Code shows an agent the text of a failed tool call and drops ``structured_content``, so
``details`` never reached it: a refused delete said ``referenced_required`` and nothing about who
links to the entity, and the agent had to search (mcp-feedback r8, a2kay-p0h0.87).
"""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING

from fastmcp import Client
from fastmcp.client.client import CallToolResult
from mcp.types import TextContent

from a2kay.mcp.server import fastmcp_server_from_components
from tests._helpers import as_list, dig
from tests._vault import init_and_build

if TYPE_CHECKING:
    from pathlib import Path


def _call(tmp_path: Path, steps: list[tuple[str, dict[str, object]]]) -> CallToolResult:
    c = init_and_build("kay-demo", vault_root=tmp_path / "vault", config_root=tmp_path / "config", plugin="numbered")
    server = fastmcp_server_from_components(c)

    async def go() -> CallToolResult:
        async with Client(server) as client:
            result = None
            for tool, args in steps:
                result = await client.call_tool(tool, args, raise_on_error=False)
            assert isinstance(result, CallToolResult)
            return result

    return asyncio.run(go())


def _text(res: CallToolResult) -> str:
    block = res.content[0]
    assert isinstance(block, TextContent)
    return block.text


def test_a_refused_delete_names_who_links_to_it(tmp_path: Path) -> None:
    res = _call(
        tmp_path,
        [
            ("create", {"type": "project", "body": "Notes.\n", "id": "1", "title": "Alpha"}),
            ("create", {"type": "project", "id": "2", "title": "Beta", "body": "Builds on [[project/1]]."}),
            ("delete", {"ref": "project/1"}),
        ],
    )
    assert res.is_error
    text = _text(res)
    assert text.startswith(str(dig(res.structured_content, "error", "message")))
    assert "project/2" in text
    assert "Hint:" in text


def test_long_details_are_cut_in_the_text_and_kept_whole_in_the_envelope(tmp_path: Path) -> None:
    steps: list[tuple[str, dict[str, object]]] = [("create", {"type": "project", "body": "Notes.\n", "id": "1", "title": "Alpha"})]
    steps += [("create", {"type": "project", "id": str(i), "title": f"P{i}", "body": "x " * 50 + "[[project/1]]"}) for i in range(2, 80)]
    res = _call(tmp_path, [*steps, ("delete", {"ref": "project/1"})])
    assert len(_text(res)) < 3_000
    assert len(as_list(dig(res.structured_content, "error", "details", "links"))) == 78
