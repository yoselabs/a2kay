"""Phase 4 flip: `main()` routes a plain `serve` to a2kay's FastMCP path.

The public MCP listener is served by a2kay's own FastMCP serve; every other
command — and `serve --internal-uds` (spoke, Phase 5) — falls through to the
a2kit App path. These pin the routing predicate that makes that split.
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


def test_serve_with_internal_uds_stays_on_a2kit() -> None:
    """The spoke's UDS transport is re-homed off a2kit in Phase 5, not yet here."""
    assert _routes_to_fastmcp_serve(["serve", "--internal-uds", "/tmp/x.sock"]) is False
    assert _routes_to_fastmcp_serve(["serve", "--internal-uds=/tmp/x.sock"]) is False
