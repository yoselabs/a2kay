"""A reply carries no empty value (a2kay-wl94.22): an absent key means empty.

Every tool is driven once over the in-memory MCP client on a throwaway vault, plus a batch
create, and the CLI's verbs run in this process; nowhere in any reply, nested items and rows
included, may a key hold ``None``, ``""``, ``[]`` or ``{}`` (``lean_wire.is_empty``). ``0`` and
``False`` are values and stay.
"""

from __future__ import annotations

import asyncio
import json
from typing import TYPE_CHECKING, Any, cast

from fastmcp import Client
from lean_wire import is_empty

from a2kay.app import init_vault
from a2kay.cli.render import render
from a2kay.cli.verbs import main
from a2kay.mcp.server import build_cli_server, fastmcp_server_from_components
from tests.contracts._surface import components, seeded_calls

if TYPE_CHECKING:
    from pathlib import Path

    import pytest


def empties(value: Any, path: str = "") -> list[str]:
    """The paths of every key in ``value`` (at any depth) that holds an empty value."""
    found: list[str] = []
    if isinstance(value, dict):
        for key, item in value.items():
            where = f"{path}/{key}"
            if is_empty(item):
                found.append(where)
            else:
                found += empties(item, where)
    elif isinstance(value, list):
        for i, item in enumerate(value):
            found += empties(item, f"{path}[{i}]")
    return found


def test_every_tool_replies_without_an_empty_value(tmp_path: Path) -> None:
    replies = seeded_calls(components(tmp_path), tmp_path)
    assert {name: empties(reply, name) for name, reply in replies.items() if empties(reply, name)} == {}


def test_the_text_a_client_reads_is_as_lean_as_the_structured_reply(tmp_path: Path) -> None:
    async def _call() -> tuple[str, Any]:
        async with Client(fastmcp_server_from_components(components(tmp_path))) as client:
            result = await client.call_tool("create", {"type": "project", "title": "Plain", "body": "Text."})
            return result.content[0].text, result.structured_content  # type: ignore[union-attr]

    text, structured = asyncio.run(_call())
    assert json.loads(text) == structured
    assert empties(structured) == []
    assert structured["changed"] is True


def test_a_batch_create_replies_without_an_empty_value_in_any_item(tmp_path: Path) -> None:
    items = [{"type": "project", "title": f"Note {n}", "body": "Text."} for n in range(10)]

    async def _call() -> Any:
        async with Client(fastmcp_server_from_components(components(tmp_path))) as client:
            return (await client.call_tool("create", {"items": items})).structured_content

    reply = asyncio.run(_call())
    assert empties(reply) == []
    assert "ref" in json.dumps(reply)


def test_a_false_flag_stays_a_value(tmp_path: Path) -> None:
    async def _call() -> Any:
        async with Client(fastmcp_server_from_components(components(tmp_path))) as client:
            made = cast(
                "dict[str, Any]",
                (await client.call_tool("create", {"type": "project", "title": "Same", "body": "Text."})).structured_content,
            )
            args = {"ref": made["ref"], "version": made["version"], "body": "Text."}
            return (await client.call_tool("update", args)).structured_content

    assert asyncio.run(_call())["changed"] is False


def test_the_cli_endpoint_replies_without_an_empty_value(tmp_path: Path) -> None:
    c = components(tmp_path)

    async def _call() -> list[Any]:
        async with Client(build_cli_server(c)) as client:
            made = (await client.call_tool("entity_create", {"type": "project", "title": "Plain", "body": "Text."})).structured_content
            doctor = await client.call_tool("graph_doctor", {})
            return [made, doctor.structured_content]

    assert [empties(reply) for reply in asyncio.run(_call())] == [[], []]


def test_the_cli_prints_no_empty_value(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    init_vault(vault_root=tmp_path / "v", config_root=tmp_path / "c")
    base = ["--vault", str(tmp_path / "v"), "--config", str(tmp_path / "c")]
    for argv in (
        ["entity", "create", "--type", "project", "--id", "n1", "--title", "Plain", "--body", "Text."],
        ["entity", "read", "--ref", "project/n1"],
        ["graph", "doctor"],
    ):
        capsys.readouterr()
        assert main([*base, *argv]) == 0
        assert empties(json.loads(capsys.readouterr().out)) == []


def test_render_leaves_out_empties_at_every_depth_and_keeps_zero_and_false() -> None:
    payload = {"a": [], "b": {"c": "", "d": None}, "e": [{"f": {}, "g": 0}], "h": False, "i": [[], 1]}
    assert json.loads(render(payload)) == {"e": [{"g": 0}], "h": False, "i": [[], 1]}
