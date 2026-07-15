"""e2e: a2kay's first-party jobs reach verbs over a2kay's OWN internal spoke (UDS).

Sunset Phase 5 re-homed the spoke off a2kit: the internal ``api``-surface FastMCP
server (:func:`build_internal_server`) is served over a ``0600`` Unix socket by
:mod:`a2kay.uds_transport`, gated by the lease-token middleware. A leased caller
writes via ``entity_create`` over the socket and a later ``entity_read`` sees the
write — one shared store handle; a tokenless / revoked caller is refused (the
spoke is not the public edge).

Driven by the FastMCP client on one event loop (a2kay uses ``asyncio.run``, no
pytest-asyncio). Verbs bind by their wire alias (``type``/``id``).
"""

from __future__ import annotations

import asyncio
import stat
from pathlib import Path

import pytest

from a2kay.app import build_components
from a2kay.spoke_auth import SPOKE_TOKEN_HEADER
from a2kay.uds_transport import connect, serve_over_uds
from tests._spoke_rig import spoke_app


def test_leased_job_writes_and_reads_over_the_spoke(tmp_path: Path, short_sock_dir: Path) -> None:
    c = build_components("spoke-test", vault_root=tmp_path / "vault", config_root=tmp_path / "config")
    token = c.leases.mint(scopes={"jobs"}, subject="job:test")
    sock = short_sock_dir / "spoke.sock"

    async def scenario() -> None:
        async with serve_over_uds(spoke_app(c), sock) as path:
            # Socket node is owner-only.
            assert stat.S_IMODE(Path(path).stat().st_mode) == 0o600
            async with connect(path, headers={SPOKE_TOKEN_HEADER: token}) as client:
                wrote = await client.call_tool(
                    "entity_create",
                    {"type": "project", "id": "200", "slug": "spoke", "frontmatter": {"title": "Spoke"}},
                )
                assert not wrote.is_error, wrote.content
                # A read over the spoke reflects the write — one shared store handle.
                read = await client.call_tool("entity_read", {"type": "project", "id": "200"})
                assert read.structured_content["id"] == "200"

    asyncio.run(scenario())


def test_tokenless_call_is_refused_over_the_spoke(tmp_path: Path, short_sock_dir: Path) -> None:
    c = build_components("spoke-notoken", vault_root=tmp_path / "vault", config_root=tmp_path / "config")
    sock = short_sock_dir / "spoke.sock"

    async def scenario() -> None:
        async with serve_over_uds(spoke_app(c), sock) as path:
            # No token → the lease gate 401s the MCP handshake; the client raises.
            with pytest.raises(Exception):  # noqa: B017 — any auth failure suffices
                async with connect(path) as client:
                    await client.list_tools()

    asyncio.run(scenario())


def test_revoked_lease_is_rejected_over_the_spoke(tmp_path: Path, short_sock_dir: Path) -> None:
    c = build_components("spoke-revoke", vault_root=tmp_path / "vault", config_root=tmp_path / "config")
    token = c.leases.mint(scopes={"jobs"}, subject="job:revoke")
    c.leases.revoke(token)  # revoked before any call → next call fails
    sock = short_sock_dir / "spoke.sock"

    async def scenario() -> None:
        async with serve_over_uds(spoke_app(c), sock) as path:
            with pytest.raises(Exception):  # noqa: B017
                async with connect(path, headers={SPOKE_TOKEN_HEADER: token}) as client:
                    await client.call_tool("entity_read", {"type": "project", "id": "1"})

    asyncio.run(scenario())
