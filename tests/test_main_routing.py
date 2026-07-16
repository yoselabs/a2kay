"""CLI routing: `main()` dispatches on the first non-flag token.

a2kay's own subcommands — `serve` (FastMCP listener + co-resident loopback-TCP spoke,
Phase 4-5) and the owner-bridge helpers `token` / `status` (no a2kit, no DuckDB) — are
handled natively; every other command falls through to the a2kit App path (CLI is
Phase 6). These pin the `_subcommand` predicate that makes that split.
"""

from __future__ import annotations

from a2kay.__main__ import _subcommand


def test_native_subcommands_are_detected() -> None:
    assert _subcommand(["serve"]) == "serve"
    assert _subcommand(["serve", "--transport", "http", "--port", "9000"]) == "serve"
    assert _subcommand(["token"]) == "token"
    assert _subcommand(["status", "--port", "8000"]) == "status"


def test_flags_are_skipped_to_find_the_subcommand() -> None:
    assert _subcommand(["serve", "--host", "127.0.0.1"]) == "serve"
    assert _subcommand(["--transport=http", "serve"]) == "serve"


def test_non_native_commands_fall_through() -> None:
    assert _subcommand([]) is None
    assert _subcommand(["entity", "read"]) == "entity"  # a real subcommand, just not native
    assert _subcommand(["--help"]) is None
