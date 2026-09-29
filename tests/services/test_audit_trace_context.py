"""The call context: trace id and principal exist before the verb runs (server-owned-history D7).

The audit row, the history commit and the change event of one call must carry the same
trace id and principal, so both are minted and resolved when the call starts and read
from one place while it runs.
"""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING, Any

import duckdb
import mcp.types
import pytest
from fastmcp import Client
from fastmcp.client.transports import StreamableHttpTransport

from a2kay.app import build_components
from a2kay.core.call_context import current_call
from a2kay.core.events import ChangeEventBus, publish_change
from a2kay.core.uri import ref as entity_ref
from a2kay.serve import build_serve_server
from a2kay.services.audit_middleware import AuditEmitter, audited
from a2kay.services.audit_store import AuditStore
from a2kay.transport.endpoint import MCP_PATH, connect, serve_mcp
from a2kay.transport.spoke_auth import SPOKE_TOKEN_HEADER
from tests._spoke_rig import serve_spoke

if TYPE_CHECKING:
    from pathlib import Path

    from a2kay.core.events import ChangeEvent


class _Verbs:
    def __init__(self, audit: AuditEmitter) -> None:
        self.audit = audit
        self.seen: list[Any] = []

    @audited("entity.read")
    def read(self) -> None:
        self.seen.append(current_call())

    @audited("entity.update")
    async def update(self) -> None:
        self.seen.append(current_call())

    @audited("admin.resync_link_names")
    def outer(self) -> None:
        self.seen.append(current_call())
        self.read()


def _emitter() -> tuple[AuditEmitter, AuditStore]:
    store = AuditStore.open(":memory:")
    return AuditEmitter(store=store, instance="t"), store


def test_the_verb_sees_the_trace_id_its_audit_row_carries() -> None:
    em, store = _emitter()
    verbs = _Verbs(em)
    verbs.read()
    asyncio.run(verbs.update())

    rows = sorted(store.query(), key=lambda r: r.verb)
    inside = {c.trace_id for c in verbs.seen}
    assert {r.trace_id for r in rows} == inside
    assert len(inside) == 2


def test_no_call_context_outside_a_verb() -> None:
    em, _ = _emitter()
    _Verbs(em).read()
    assert current_call() is None


def test_off_any_request_the_principal_is_cli() -> None:
    em, store = _emitter()
    verbs = _Verbs(em)
    verbs.read()
    assert verbs.seen[0].principal == "cli"
    assert store.query()[0].principal == "cli"
    assert store.query()[0].session_id is None


def test_a_nested_verb_reuses_the_outer_trace() -> None:
    em, store = _emitter()
    verbs = _Verbs(em)
    verbs.outer()
    rows = store.query()
    assert len(rows) == 2
    assert len({r.trace_id for r in rows}) == 1
    assert verbs.seen[0] == verbs.seen[1]


def test_a_change_event_carries_the_calls_trace_and_principal() -> None:
    em, _ = _emitter()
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


def test_audit_rows_are_schema_version_2_with_session_id() -> None:
    em, store = _emitter()
    _Verbs(em).read()
    row = store.query()[0]
    assert row.schema_version == 2
    assert row.session_id is None


def test_version_1_rows_stay_readable(tmp_path: Path) -> None:
    path = tmp_path / "audit.duckdb"
    conn = duckdb.connect(str(path))
    conn.execute(
        """CREATE TABLE audit_log (ts TIMESTAMP NOT NULL, instance TEXT NOT NULL, principal TEXT,
        verb TEXT NOT NULL, args_redacted JSON, result TEXT NOT NULL, latency_ms INTEGER,
        trace_id TEXT NOT NULL, schema_version INTEGER NOT NULL)"""
    )
    conn.execute(
        "INSERT INTO audit_log VALUES (now(), 'old', 'sess-1', 'entity.read', '{}', 'ok', 3, 'tr-1', 1)",
    )
    conn.close()

    with AuditStore.open(path) as store:
        old = store.query()
        assert [(r.trace_id, r.schema_version, r.session_id) for r in old] == [("tr-1", 1, None)]
        em = AuditEmitter(store=store, instance="new")
        _Verbs(em).read()
        assert {r.schema_version for r in store.query()} == {1, 2}


@pytest.mark.net
def test_mcp_sessions_carry_the_client_name_and_their_own_session_id(tmp_path: Path) -> None:
    c = build_components("trace-mcp", vault_root=tmp_path / "vault", config_root=tmp_path / "config")
    server = build_serve_server(c, transport="http", enable_spoke=False)
    rows: list[Any] = []
    info = mcp.types.Implementation(name="claude-code", version="1.0")

    async def scenario() -> None:
        async with serve_mcp(server.http_app(path=MCP_PATH)) as url:
            ca = Client(StreamableHttpTransport(url), client_info=info)
            cb = Client(StreamableHttpTransport(url), client_info=info)
            async with ca, cb:
                for client, id_ in ((ca, "601"), (cb, "602")):
                    wrote = await client.call_tool(
                        "entity_create", {"type": "project", "id": id_, "slug": f"p-{id_}", "frontmatter": {"title": id_}}
                    )
                    assert not wrote.is_error, wrote.content
            rows.extend(c.audit.query(verb="entity.create"))

    asyncio.run(scenario())

    assert {r.principal for r in rows} == {"mcp:claude-code"}
    assert len({r.session_id for r in rows}) == 2
    assert None not in {r.session_id for r in rows}


@pytest.mark.net
def test_a_job_call_over_the_spoke_is_attributed_to_the_job_and_its_run(tmp_path: Path) -> None:
    c = build_components("trace-spoke", vault_root=tmp_path / "vault", config_root=tmp_path / "config")
    token = c.leases.mint(scopes={"jobs"}, subject="job:adopt_inbox", claims={"run_id": "run-7"})
    seen: list[Any] = []
    c.events.subscribe(seen.append)

    async def scenario() -> None:
        async with serve_spoke(c) as url, connect(url, headers={SPOKE_TOKEN_HEADER: token}) as client:
            wrote = await client.call_tool(
                "entity_create", {"type": "project", "id": "300", "slug": "job", "frontmatter": {"title": "Job"}}
            )
            assert not wrote.is_error, wrote.content

    asyncio.run(scenario())

    row = c.audit.query(verb="entity.create")[0]
    assert row.principal == "job:adopt_inbox"
    assert seen[0].principal == "job:adopt_inbox"
    assert seen[0].job_run == "run-7"
