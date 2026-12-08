"""The MCP tool list: eight tools, annotated, no output schema, inside 12 KB, as committed.

mcp-wire-v2 D12.2 (mcp-surface: "The MCP tool list stays inside a size budget", "Every MCP
tool is annotated", "MCP tool names carry no router prefix").

Measured with this method — a fresh vault, the in-memory ``fastmcp.Client``, compact JSON
of ``list_tools()`` with unset members left out:

- baseline bc1e6b4: 12 tools, 23,411 B, of which output schemas 13,387 B (9,832 B without);
- impl/mcp-wire-v2: 8 tools, no output schemas, 7,935 B; the budget is 12,288 B;
- entity-sensitivity: the ``sensitive`` opt-in on ``find`` and ``read`` and a clause in each
  description, 9,166 B;
- every rule a write rule (ADR 0052): create and update say the body and label rules, a link not
  created yet waits; find and intro said with fewer words to pay for it, 12,260 B;
- kernel kinds renamed (ADR 0053): update's example names an ``observation``, five bytes more;
- a body from a local file (a2kay-6x01.1): ``body_file`` on create and update, paid for by leaving
  ``"default": null`` out of every schema (600 B) and descriptions on one line, 12,006 B;
- batch writes (ADR 0061): ``create`` takes ``items``, the call's own type, parent, fields and attach being their
  defaults (``SNAPSHOT``); the budget moves up, the first raise:
  one call instead of hundreds pays for itself in the first filing job;
- batch update and delete (ADR 0070): ``items`` on both, 13,766 B;
- a batch find (ADR 0071): ``queries`` on find, 13,978 B (+212); the budget moves to 13,978 B;
- a batch read (ADR 0074): ``refs`` on read, 13,976 B (-2): paid for by shorter sentences on read and by leaving
  ``"additionalProperties": true`` out of every schema (252 B); the budget does not move.

- the trim (a2kay-p9q): the ``null`` alternative of an optional argument left out of every schema (28 B on each),
  the schema docstrings of ``attach`` and ``sensitive`` shortened, 12,288 B; the budget goes back down to it.

- the readability run (a2kay-6cwt, owner 2026-11-13): the budget goes up to 12,500 B for the escape clause of find, `links_cut` on read
  and the four columns an agent could not read (`weak`, `hits`, `when_source`, `children`).

- sensitivity off by default (ADR 0077, a2kay-ba8o.41): the snapshot is the list of a vault that does not enforce it,
  `sensitive` and its sentences gone from find and read; a vault that turns it on gets the former list, 12,288 B, the
  same budget (`test_a_vault_that_enforces_sensitivity_offers_the_opt_in_inside_the_same_budget`).

- `validate_only` on create and update (a2kay-sdz9): two arguments and a sentence on each, paid for by leaving out the
  `"default": false` of every boolean and the `"additionalProperties": false` of every object inside an argument (the
  server still refuses an unknown key), and a shorter `sensitive` note: snapshot 11,549 B, sensitivity on 12,110 B.

A change to any description or schema fails ``test_the_tool_list_is_the_committed_snapshot``
and shows the difference. Regenerate on purpose with ``A2KAY_UPDATE_SNAPSHOT=1``.
"""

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
#: The budget every agent context pays for a2kay's tool list.
BUDGET = 12_500

#: (readOnly, destructive, idempotent) per tool — design D6. openWorld is false for all.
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
    """The parameters a tool's input schema declares."""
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
    # Off is the default (ADR 0077) and what the snapshot pins; on adds `sensitive` to find and read, and must fit the same 12,500 B.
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
    """The tool list says no `additionalProperties: true` (JSON Schema's default), yet every tool's own
    arguments stay closed: an unknown top-level argument is refused, the usual way."""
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
    """Leaving `additionalProperties: true` out of the schema must not close `fields`, `where`, `add`, `remove`
    or an `items` / `refs` / `queries` entry: each is read by its verb, never refused by the tool's arguments."""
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
        # A refusal by the verb, or an item's own refusal inside a batch: never the argument wire's.
        assert code not in {"unknown_argument", "invalid_argument_wire"}, (name, args, data)
        if "queries" in args or "refs" in args or "items" in args:
            assert not result.is_error, (name, data)


def test_no_argument_advertises_a_null_alternative_yet_an_explicit_null_is_still_accepted(tmp_path: Path) -> None:
    """The schemas say an optional argument is its type, not its type or null (28 B each, a2kay-p9q); a client that
    sends null for an argument it does not use is still served."""
    c = components(tmp_path)
    assert '{"type":"null"}' not in compact([t["inputSchema"] for t in tool_list(c)])

    async def _call() -> CallToolResult:
        async with Client(fastmcp_server_from_components(c)) as client:
            return await client.call_tool("find", {"text": None, "type": "note", "limit": None})

    assert not asyncio.run(_call()).is_error
