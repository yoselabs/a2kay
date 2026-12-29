from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING

import mcp.types
import pytest
from fastmcp import Client
from fastmcp.client.transports import StreamableHttpTransport

from a2kay.core.calls.call_context import current_call
from a2kay.core.events import ChangeEventBus, publish_change
from a2kay.core.uri import ref as entity_ref
from a2kay.serve import build_serve_server
from a2kay.services.audit.middleware import AuditEmitter, audited
from a2kay.services.audit.store import AuditStore
from a2kay.transport.endpoint import MCP_PATH, connect, serve_mcp
from a2kay.transport.spoke_auth import SPOKE_TOKEN_HEADER
from tests._history import RecordingHistory
from tests._spoke_rig import serve_spoke
from tests._vault import init_and_build

if TYPE_CHECKING:
    from pathlib import Path

    from a2kay.core.events import ChangeEvent
    from a2kay.services.audit.store import AuditEntry


def _emitter(tmp_path: Path) -> tuple[AuditEmitter, AuditStore]:
    store = AuditStore.open(tmp_path / "audit.jsonl")
    return AuditEmitter(store=store, instance="t"), store


def test_a_change_event_carries_the_calls_trace_and_principal(tmp_path: Path) -> None:
    em, _ = _emitter(tmp_path)
    bus = ChangeEventBus()
    events: list[ChangeEvent] = []
    bus.subscribe(events.append)

    class _Writer:
        audit = em

        @audited("entity.create")
        def create(self) -> str:
            publish_change(bus, entity_ref("note", "robin"), "created", instance="t")
            call = current_call()
            assert call is not None
            return call.trace_id

    trace = _Writer().create()
    assert events[0].trace_id == trace
    assert events[0].principal == "cli"


@pytest.mark.net
def test_mcp_sessions_carry_the_client_name_and_their_own_session_id(tmp_path: Path) -> None:
    c = init_and_build("trace-mcp", vault_root=tmp_path / "vault", config_root=tmp_path / "config")
    server = build_serve_server(c, transport="http", enable_spoke=False)
    rows: list[AuditEntry] = []
    info = mcp.types.Implementation(name="claude-code", version="1.0")

    async def scenario() -> None:
        async with serve_mcp(server.http_app(path=MCP_PATH)) as url:
            ca = Client(StreamableHttpTransport(url), client_info=info)
            cb = Client(StreamableHttpTransport(url), client_info=info)
            async with ca, cb:
                for client, id_ in ((ca, "601"), (cb, "602")):
                    wrote = await client.call_tool("create", {"type": "project", "body": "Notes.\n", "id": id_, "title": f"P {id_}"})
                    assert not wrote.is_error, wrote.content
            rows.extend(c.audit.query(verb="entity.create"))

    asyncio.run(scenario())

    assert {r.principal for r in rows} == {"mcp:claude-code"}
    assert len({r.session_id for r in rows}) == 2
    assert None not in {r.session_id for r in rows}


@pytest.mark.net
@pytest.mark.parametrize("paid", [None, False, True, "no"])
def test_a_job_call_over_the_spoke_is_attributed_to_the_job_and_its_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, paid: object
) -> None:
    monkeypatch.setenv("A2KAY_SYNC_MERGE", "records")
    c = init_and_build("trace-spoke", vault_root=tmp_path / "vault", config_root=tmp_path / "config")
    token = c.leases.mint(scopes={"jobs"}, subject="job:adopt_inbox", claims={"run_id": "run-7", "job_paid": paid})
    history = RecordingHistory(c.layout.vault_root)
    c.write_scope.history = history
    seen: list[ChangeEvent] = []
    c.events.subscribe(seen.append)

    async def scenario() -> None:
        async with serve_spoke(c) as url, connect(url, headers={SPOKE_TOKEN_HEADER: token}) as client:
            wrote = await client.call_tool("entity_create", {"type": "project", "body": "Notes.\n", "id": "300", "title": "Job"})
            assert not wrote.is_error, wrote.content

    asyncio.run(scenario())

    row = c.audit.query(verb="entity.create")[0]
    assert row.principal == "job:adopt_inbox"
    assert seen[0].principal == "job:adopt_inbox"
    assert seen[0].job_run == "run-7"
    assert ("A2kay-Job-Paid", "no" if paid is False else "yes") in history.commits[0].trailers
