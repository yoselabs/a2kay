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
            read = await client.call_tool("entity_read", {"ref": "project/200"})
            decoded = _decode(read)
            assert isinstance(decoded, dict)
            assert (decoded["ref"], decoded["title"]) == ("project/200", "Spoke")

    asyncio.run(scenario())


def test_tokenless_call_is_refused_over_the_spoke(tmp_path: Path) -> None:
    c = init_and_build("spoke-notoken", vault_root=tmp_path / "vault", config_root=tmp_path / "config")

    async def scenario() -> None:
        async with serve_spoke(c) as url:
            with pytest.raises(Exception):  # noqa: B017
                async with connect(url) as client:
                    await client.list_tools()

    asyncio.run(scenario())


def test_revoked_lease_is_rejected_over_the_spoke(tmp_path: Path) -> None:
    c = init_and_build("spoke-revoke", vault_root=tmp_path / "vault", config_root=tmp_path / "config")
    token = c.leases.mint(scopes={"jobs"}, subject="job:revoke")
    c.leases.revoke(token)

    async def scenario() -> None:
        async with serve_spoke(c) as url:
            with pytest.raises(Exception):  # noqa: B017
                async with connect(url, headers={SPOKE_TOKEN_HEADER: token}) as client:
                    await client.call_tool("entity_read", {"ref": "project/1"})

    asyncio.run(scenario())
