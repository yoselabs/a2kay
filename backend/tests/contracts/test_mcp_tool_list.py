from __future__ import annotations

import asyncio
import json
import os
from pathlib import Path
from typing import TYPE_CHECKING

from fastmcp import Client

from a2kay.mcp.server import fastmcp_server_from_components
from tests._helpers import as_map, as_str, dig, structured
from tests._vault import init_and_build
from tests.contracts._surface import TOOLS, compact, components, tool_list

if TYPE_CHECKING:
    from fastmcp.client.client import CallToolResult

SNAPSHOT = Path(__file__).parent / "mcp_tool_list.snapshot.json"
BUDGET = 12_500

HINTS: dict[str, tuple[bool, bool, bool]] = {
    "intro": (True, False, True),
    "find": (True, False, True),
    "read": (True, False, True),
    "attachment": (True, False, True),
    "create": (False, False, False),
    "feedback": (False, False, False),
    "update": (False, True, True),
    "delete": (False, True, True),
}


def _tools(tmp_path: Path) -> list[dict[str, object]]:
    return tool_list(components(tmp_path))


def _properties(tool: dict[str, object]) -> dict[str, object]:
    return as_map(as_map(tool["inputSchema"])["properties"])


def _description(tool: dict[str, object]) -> str:
    return as_str(tool.get("description") or "")


def test_exactly_the_eight_tools(tmp_path: Path) -> None:
    assert {t["name"] for t in _tools(tmp_path)} == TOOLS


def test_no_tool_name_carries_a_router_prefix(tmp_path: Path) -> None:
    prefixes = ("entity_", "graph_", "meta_", "search_", "admin_", "ontology_")
    assert [t["name"] for t in _tools(tmp_path) if as_str(t["name"]).startswith(prefixes)] == []


def test_no_tool_publishes_an_output_schema(tmp_path: Path) -> None:
    assert [t["name"] for t in _tools(tmp_path) if "outputSchema" in t] == []


def test_every_tool_carries_the_four_annotations(tmp_path: Path) -> None:
    for tool in _tools(tmp_path):
        notes = as_map(tool["annotations"])
        read_only, destructive, idempotent = HINTS[as_str(tool["name"])]
        assert notes["readOnlyHint"] is read_only, tool["name"]
        assert notes["destructiveHint"] is destructive, tool["name"]
        assert notes["idempotentHint"] is idempotent, tool["name"]
        assert notes["openWorldHint"] is False, tool["name"]


def test_every_tool_has_a_description(tmp_path: Path) -> None:
    assert [t["name"] for t in _tools(tmp_path) if not _description(t).strip()] == []


def test_find_says_what_a_degraded_or_compact_text_page_carries(tmp_path: Path) -> None:
    find = _description(next(t for t in _tools(tmp_path) if t["name"] == "find"))
    for phrase in ("semantic off|partial", "a text row adds match, missing"):
        assert phrase in find, phrase


def test_the_tool_list_fits_the_budget(tmp_path: Path) -> None:
    size = len(compact(_tools(tmp_path)).encode())
    assert size <= BUDGET, f"list_tools() is {size} B, over the {BUDGET} B budget"


def test_a_vault_that_enforces_sensitivity_offers_the_opt_in_inside_the_same_budget(tmp_path: Path) -> None:
    c = init_and_build("kay-demo", vault_root=tmp_path / "vault", config_root=tmp_path / "config", sensitivity=True)
    tools = {as_str(t["name"]): t for t in tool_list(c)}
    assert all("sensitive" in _properties(tools[name]) for name in ("find", "read"))
    assert len(compact(list(tools.values())).encode()) <= BUDGET


def test_a_vault_that_does_not_enforce_sensitivity_offers_no_opt_in(tmp_path: Path) -> None:
    tools = {as_str(t["name"]): t for t in _tools(tmp_path)}
    for name in ("find", "read"):
        assert "sensitive" not in _properties(tools[name])
        assert "withheld" not in _description(tools[name]).lower().replace("a bad or withheld one", "")
        assert "`sensitive`" not in _description(tools[name])


def test_the_tool_list_is_the_committed_snapshot(tmp_path: Path) -> None:
    served = json.loads(compact(sorted(_tools(tmp_path), key=lambda t: as_str(t["name"]))))
    if os.environ.get("A2KAY_UPDATE_SNAPSHOT"):
        SNAPSHOT.write_text(json.dumps(served, indent=1, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")
    committed = json.loads(SNAPSHOT.read_text(encoding="utf-8"))
    assert served == committed, "the MCP surface changed: review the diff, then regenerate the snapshot"


def test_a_routable_bind_hides_attach_and_keeps_the_tool_set(tmp_path: Path) -> None:
    c = components(tmp_path)
    near = {as_str(t["name"]): t for t in tool_list(c, same_host=True)}
    far = {as_str(t["name"]): t for t in tool_list(c, same_host=False)}
    assert set(near) == set(far) == TOOLS
    for name in ("create", "update"):
        assert {"attach", "body_file"} <= set(_properties(near[name]))
        assert not {"attach", "body_file"} & set(_properties(far[name]))


def test_spoke_only_arguments_are_not_shown_to_an_agent(tmp_path: Path) -> None:
    tools = {as_str(t["name"]): _properties(t) for t in _tools(tmp_path)}
    assert "created" not in tools["create"]
    assert "projection" not in tools["update"]
    assert "bound" not in tools["attachment"]


def test_the_schemas_leave_out_the_open_object_default_but_keep_every_tool_closed(tmp_path: Path) -> None:
    c = components(tmp_path)
    for tool in tool_list(c):
        assert dig(tool, "inputSchema", "additionalProperties") is False, tool["name"]
        assert '"additionalProperties":true' not in compact(tool), tool["name"]

    async def _call(name: str, args: dict[str, object]) -> CallToolResult:
        async with Client(fastmcp_server_from_components(c)) as client:
            return await client.call_tool(name, args, raise_on_error=False)

    refused = asyncio.run(_call("read", {"ref": "project/7", "refz": "project/7"}))
    assert refused.is_error
    assert dig(refused.structured_content, "error", "code") == "unknown_argument"


def test_free_form_objects_still_accept_any_key_through_the_real_validator(tmp_path: Path) -> None:
    c = components(tmp_path)
    calls: list[tuple[str, dict[str, object]]] = [
        ("find", {"where": {"anything": 1}}),
        ("find", {"queries": [{"text": "tide", "anything": 1}]}),
        ("read", {"refs": [{"ref": "project/7", "anything": 1}]}),
        ("create", {"type": "project", "title": "T", "fields": {"anything": 1}}),
        ("create", {"items": [{"anything": 1}]}),
        (
            "update",
            {"ref": "project/404", "version": "v", "fields": {"anything": 1}, "add": {"anything": [1]}, "remove": {"anything": [1]}},
        ),
        ("update", {"items": [{"ref": "project/404", "anything": 1}]}),
        ("delete", {"items": [{"ref": "project/404", "anything": 1}]}),
    ]

    async def _all() -> list[CallToolResult]:
        async with Client(fastmcp_server_from_components(c)) as client:
            return [await client.call_tool(name, args, raise_on_error=False) for name, args in calls]

    for (name, args), result in zip(calls, asyncio.run(_all()), strict=True):
        data = structured(result)
        code = dig(data, "error", "code") if result.is_error else None
        assert code not in {"unknown_argument", "invalid_argument_wire"}, (name, args, data)
        if "queries" in args or "refs" in args or "items" in args:
            assert not result.is_error, (name, data)


def test_no_argument_advertises_a_null_alternative_yet_an_explicit_null_is_still_accepted(tmp_path: Path) -> None:
    c = components(tmp_path)
    assert '{"type":"null"}' not in compact([t["inputSchema"] for t in tool_list(c)])

    async def _call() -> CallToolResult:
        async with Client(fastmcp_server_from_components(c)) as client:
            return await client.call_tool("find", {"text": None, "type": "note", "limit": None})

    assert not asyncio.run(_call()).is_error
