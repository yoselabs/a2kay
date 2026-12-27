"""e2e: a2kay's first-party jobs reach verbs over a2kay's OWN internal spoke (TCP).

Sunset re-homed the spoke off a2kit and then off UDS: the internal ``api``-surface
FastMCP server (:func:`build_internal_server`) is served over a loopback-TCP port
by :mod:`a2kay.transport.endpoint`, gated by the lease-token middleware. A leased caller
writes via ``entity_create`` over the socket and a later ``entity_read`` sees the
write — one shared store handle; a tokenless / revoked caller is refused (the
spoke is not the public edge).

Driven by the FastMCP client on one event loop (a2kay uses ``asyncio.run``, no
pytest-asyncio). Verbs bind by their wire alias (``type``/``id``).
"""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING

import pytest

from a2kay.services.jobs.spoke_client import _decode
from a2kay.transport.endpoint import connect
from a2kay.transport.spoke_auth import SPOKE_TOKEN_HEADER
from tests._spoke_rig import serve_spoke
from tests._vault import init_and_build

if TYPE_CHECKING:
    from pathlib import Path

pytestmark = pytest.mark.net


def test_leased_job_writes_and_reads_over_the_spoke(tmp_path: Path) -> None:
    c = init_and_build("spoke-test", vault_root=tmp_path / "vault", config_root=tmp_path / "config")
    token = c.leases.mint(scopes={"jobs"}, subject="job:test")

    async def scenario() -> None:
        async with serve_spoke(c) as url, connect(url, headers={SPOKE_TOKEN_HEADER: token}) as client:
            wrote = await client.call_tool(
                "entity_create",
                {"type": "project", "body": "Notes.\n", "id": "200", "title": "Spoke"},
            )
            assert not wrote.is_error, wrote.content
            # A read over the spoke reflects the write — one shared store handle.
            read = await client.call_tool("entity_read", {"ref": "project/200"})
            # The spoke declares output schemas (the models' own, a2kay-rer8): `.data` is a typed object FastMCP builds, and
            # the job's SpokeClient decodes it to the JSON dict.
            decoded = _decode(read)
            assert isinstance(decoded, dict)
            assert (decoded["ref"], decoded["title"]) == ("project/200", "Spoke")

    asyncio.run(scenario())


def test_tokenless_call_is_refused_over_the_spoke(tmp_path: Path) -> None:
    c = init_and_build("spoke-notoken", vault_root=tmp_path / "vault", config_root=tmp_path / "config")

    async def scenario() -> None:
        async with serve_spoke(c) as url:
            # No token → the lease gate 401s the MCP handshake; the client raises.
            with pytest.raises(Exception):  # noqa: B017 — any auth failure suffices
                async with connect(url) as client:
                    await client.list_tools()

    asyncio.run(scenario())


def test_revoked_lease_is_rejected_over_the_spoke(tmp_path: Path) -> None:
    c = init_and_build("spoke-revoke", vault_root=tmp_path / "vault", config_root=tmp_path / "config")
    token = c.leases.mint(scopes={"jobs"}, subject="job:revoke")
    c.leases.revoke(token)  # revoked before any call → next call fails

    async def scenario() -> None:
        async with serve_spoke(c) as url:
            with pytest.raises(Exception):  # noqa: B017
                async with connect(url, headers={SPOKE_TOKEN_HEADER: token}) as client:
                    await client.call_tool("entity_read", {"ref": "project/1"})

    asyncio.run(scenario())
