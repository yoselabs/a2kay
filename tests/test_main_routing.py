"""serve routing: `main()` sends every `serve` to a2kay's FastMCP path.

The public MCP listener (Phase 4) AND the co-resident internal spoke (Phase 5)
are now served by a2kay's own FastMCP serve — so `serve --internal-uds` routes
to FastMCP too. Only non-`serve` commands fall through to the a2kit App path
(CLI is Phase 6). These pin the routing predicate that makes that split.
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


def test_serve_with_internal_uds_routes_to_fastmcp() -> None:
    """Phase 5 re-homed the spoke off a2kit, so serve --internal-uds is FastMCP's now."""
    assert _routes_to_fastmcp_serve(["serve", "--internal-uds", "/tmp/x.sock"]) is True
    assert _routes_to_fastmcp_serve(["serve", "--internal-uds=/tmp/x.sock"]) is True
