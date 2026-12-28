from __future__ import annotations

import asyncio
import json
from typing import TYPE_CHECKING

from fastmcp import Client
from lean_wire import is_empty
from mcp.types import TextContent

from a2kay.app import init_vault
from a2kay.cli.render import render
from a2kay.cli.verbs import main
from a2kay.mcp.server import build_cli_server, fastmcp_server_from_components
from tests._helpers import as_list, as_map, dig, structured
from tests.contracts._surface import components, seeded_calls

if TYPE_CHECKING:
    from pathlib import Path

    import pytest
    from fastmcp.client.client import CallToolResult


def empties(value: object, path: str = "") -> list[str]:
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


def _text(result: CallToolResult) -> str:
    block = result.content[0]
    assert isinstance(block, TextContent), block
    return block.text


def test_an_agent_row_list_is_sent_as_tsv_and_the_cli_endpoint_keeps_objects(tmp_path: Path) -> None:

    async def _call() -> dict[str, CallToolResult]:
        c = components(tmp_path)
        async with Client(fastmcp_server_from_components(c)) as client:
            for n in range(3):
                await client.call_tool("create", {"type": "project", "title": f"Harbor {n}", "body": "Notes.\n"})
            out = {
                "find": await client.call_tool("find", {"type": "project"}),
                "batch": await client.call_tool("find", {"queries": ["Harbor", {"type": "project", "limit": 2}]}),
                "empty": await client.call_tool("find", {"type": "decision"}),
            }
        async with Client(build_cli_server(c)) as client:
            out["cli"] = await client.call_tool("graph_query", {"type": "project"})
        return out

    calls = asyncio.run(_call())
    page = json.loads(_text(calls["find"]))
    assert page["_items_format"] == "tsv"
    header, *rows = page["items"].rstrip("\n").split("\n")
    assert header.split("\t")[:2] == ["ref", "title"]
    assert [r.split("\t")[0] for r in rows] == ["project/harbor-0", "project/harbor-1", "project/harbor-2"]
    batch = json.loads(_text(calls["batch"]))["results"]
    assert [q["_items_format"] for q in batch] == ["tsv", "tsv"]
    assert len(batch[1]["items"].rstrip("\n").split("\n")) == 3
    assert "items" not in json.loads(_text(calls["empty"]))
    harbor = ["project/harbor-0", "project/harbor-1", "project/harbor-2"]
    assert [as_map(r)["ref"] for r in as_list(dig(calls["cli"].structured_content, "items"))] == harbor
    assert [as_map(r)["ref"] for r in as_list(structured(calls["find"])["items"])] == harbor


def test_every_batch_verb_says_a_shared_refusal_hint_once(tmp_path: Path) -> None:

    async def _call() -> dict[str, CallToolResult]:
        c = components(tmp_path)
        async with Client(fastmcp_server_from_components(c)) as client:
            made = await client.call_tool("create", {"type": "project", "title": "Harbor", "body": "Notes.\n"})
            ref = structured(made)["ref"]
            bad_where = {"type": "project", "where": {"nofield": "x"}}
            calls = {
                "read": ("read", {"refs": [{"ref": ref, "options": {"outline": True}}] * 3}),
                "find": ("find", {"queries": [bad_where, bad_where, bad_where]}),
                "update": ("update", {"items": [{"ref": ref, "version": "deadbeef", "title": t} for t in "ABC"]}),
                "delete": ("delete", {"items": [{"ref": ref, "version": "deadbeef"}] * 3}),
            }
            return {name: await client.call_tool(tool, args, raise_on_error=False) for name, (tool, args) in calls.items()}

    replies = {name: json.loads(_text(r)) for name, r in asyncio.run(_call()).items()}
    for name, reply in replies.items():
        refusals = reply["results"]
        assert len(refusals) == 3, name
        assert reply["hint"], name
        assert all("hint" not in r and not r["message"].startswith(r["code"]) for r in refusals), name


def test_every_tool_replies_without_an_empty_value(tmp_path: Path) -> None:
    replies = seeded_calls(components(tmp_path), tmp_path)
    assert {name: empties(reply, name) for name, reply in replies.items() if empties(reply, name)} == {}


def test_an_agent_reply_is_sent_once_as_lean_text(tmp_path: Path) -> None:

    async def _call() -> dict[str, CallToolResult]:
        c = components(tmp_path)
        out: dict[str, CallToolResult] = {}
        async with Client(fastmcp_server_from_components(c)) as client:
            ok = await client.call_tool("create", {"type": "project", "title": "Plain", "body": "Text."})
            ref = json.loads(_text(ok))["ref"]
            out["agent_ok"] = ok
            out["agent_read"] = await client.call_tool("read", {"ref": ref})
            out["agent_find"] = await client.call_tool("find", {"text": "Plain"})
            out["agent_error"] = await client.call_tool("read", {"ref": "project/missing"}, raise_on_error=False)
        async with Client(build_cli_server(c)) as client:
            out["cli"] = await client.call_tool("entity_read", {"ref": ref})
        return out

    calls = asyncio.run(_call())
    for name in ("agent_ok", "agent_read", "agent_find"):
        assert calls[name].structured_content is None, name
        reply = json.loads(_text(calls[name]))
        assert empties(reply) == [], name
    assert json.loads(_text(calls["agent_ok"]))["changed"] is True
    assert calls["agent_error"].is_error
    assert dig(calls["agent_error"].structured_content, "error", "code") == "not_found"
    assert dig(calls["cli"].structured_content, "ref") == json.loads(_text(calls["agent_read"]))["ref"]


def test_a_batch_create_replies_without_an_empty_value_in_any_item(tmp_path: Path) -> None:
    items = [{"type": "project", "title": f"Note {n}", "body": "Text."} for n in range(10)]

    async def _call() -> dict[str, object]:
        async with Client(fastmcp_server_from_components(components(tmp_path))) as client:
            return structured(await client.call_tool("create", {"items": items}))

    reply = asyncio.run(_call())
    assert empties(reply) == []
    assert "ref" in json.dumps(reply)


def test_a_false_flag_stays_a_value(tmp_path: Path) -> None:
    async def _call() -> dict[str, object]:
        async with Client(fastmcp_server_from_components(components(tmp_path))) as client:
            made = structured(await client.call_tool("create", {"type": "project", "title": "Same", "body": "Text."}))
            args = {"ref": made["ref"], "version": made["version"], "body": "Text."}
            return structured(await client.call_tool("update", args))

    assert asyncio.run(_call())["changed"] is False


def test_the_cli_endpoint_replies_without_an_empty_value(tmp_path: Path) -> None:
    c = components(tmp_path)

    async def _call() -> list[object]:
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
