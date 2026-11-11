"""The client attach-recipe generator (serve-owner-bridge §2).

The menu-bar shell's "Copy .mcp.json snippet" and the CLI both emit the *exact*
`mcpServers` http entry a new session needs to attach to the shared server — url,
and port; the server holds no token (ADR 0066). These golden tests pin that entry so the
copied snippet pastes into `.mcp.json` and attaches with no further edits.
"""

from __future__ import annotations

import json

from a2kay.core.ports import DEFAULT_PORT
from a2kay.owner.attach_recipe import build_attach_entry, mcp_json_snippet


def test_default_instance_entry_is_the_canonical_a2kay_http_block() -> None:
    assert build_attach_entry(port=8000) == {
        "mcpServers": {
            "a2kay": {
                "type": "http",
                "url": "http://127.0.0.1:8000/mcp/",
            }
        }
    }


def test_the_entry_without_a_port_points_at_the_default_port() -> None:
    entry = build_attach_entry()
    assert entry["mcpServers"]["a2kay"]["url"] == f"http://127.0.0.1:{DEFAULT_PORT}/mcp/"  # type: ignore[index]


def test_named_instance_gets_a_distinct_server_key_for_coexistence() -> None:
    # A non-default instance keys under `a2kay-<instance>` so two daemons can
    # coexist in one `.mcp.json` without clobbering each other.
    entry = build_attach_entry(instance="work", host="127.0.0.1", port=8100)
    servers = entry["mcpServers"]
    assert isinstance(servers, dict)
    assert set(servers) == {"a2kay-work"}
    assert servers["a2kay-work"]["url"] == "http://127.0.0.1:8100/mcp/"


def test_snippet_is_pasteable_json_with_no_credential() -> None:
    snippet = mcp_json_snippet(port=8000)
    assert json.loads(snippet) == build_attach_entry(port=8000)
    assert "\n  " in snippet  # pretty-printed for a human to paste
    assert "oken" not in snippet
