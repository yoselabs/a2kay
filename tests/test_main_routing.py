"""serve routing: `main()` sends every `serve` to a2kay's FastMCP path.

The public MCP listener (Phase 4) AND the co-resident internal loopback-TCP spoke
are now served by a2kay's own FastMCP serve — so every `serve` routes to FastMCP.
Only non-`serve` commands fall through to the a2kit App path (CLI is Phase 6).
These pin the routing predicate that makes that split.
"""

from __future__ import annotations

from a2kay.__main__ import _routes_to_fastmcp_serve


def test_plain_serve_routes_to_fastmcp() -> None:
    assert _routes_to_fastmcp_serve(["serve"]) is True
    assert _routes_to_fastmcp_serve(["serve", "--transport", "http", "--port", "9000"]) is True


def test_non_serve_commands_stay_on_a2kit() -> None:
    assert _routes_to_fastmcp_serve([]) is False
    assert _routes_to_fastmcp_serve(["entity", "read"]) is False
    assert _routes_to_fastmcp_serve(["--help"]) is False


def test_serve_with_extra_flags_routes_to_fastmcp() -> None:
    """The spoke binds its own loopback port, so any serve (with any flags) is FastMCP's."""
    assert _routes_to_fastmcp_serve(["serve", "--host", "127.0.0.1"]) is True
    assert _routes_to_fastmcp_serve(["serve", "--transport=http"]) is True
