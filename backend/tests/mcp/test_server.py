from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from typing import TYPE_CHECKING

from fastmcp import Client

from a2kay.mcp.server import fastmcp_server_from_components
from a2kay.services.jobs.status_notes import StatusIssue, StatusNote
from tests._verbs import verbs_of

if TYPE_CHECKING:
    from a2kay.app import Components


_OWNER_API_VERBS = frozenset(
    {
        "admin_health",
        "admin_history_status",
        "admin_instance_info",
        "admin_job_status",
        "admin_list_jobs",
        "admin_problems",
        "entity_attachment",
        "entity_read",
        "graph_activity",
        "graph_backlinks",
        "graph_broken_refs",
        "graph_contained_in",
        "graph_contains",
        "graph_doctor",
        "graph_edges",
        "graph_kind_links",
        "graph_overview",
        "graph_pending",
        "graph_query",
        "graph_recent",
        "graph_validate_vault",
        "graph_walk",
        "meta_intro",
        "ontology_list_types",
        "ontology_ui",
        "search_search",
    }
)


def test_the_owner_api_answers_only_the_listed_reads(components: Components) -> None:
    assert {d.name for d in verbs_of(components) if "api" in d.expose and d.read_only} == _OWNER_API_VERBS


def test_peer_sync_warning_is_announced_without_stopping_local_writes(components: Components) -> None:
    note = StatusNote(
        server="harbor",
        issues=[
            StatusIssue(
                subject="sync",
                code="sync_stopped",
                since=datetime(2026, 12, 30, tzinfo=UTC),
                reason="conflict",
                fix="resolve harbor",
            )
        ],
    )
    components.job_health.set_peers(note.warnings())

    async def go() -> None:
        async with Client(fastmcp_server_from_components(components)) as client:
            result = await client.call_tool("create", {"type": "project", "title": "Fictional pier", "body": "Repair notes."})
            assert not result.is_error
            text = str(result.content)
            assert "on harbor: sync" in text
            assert "STOP," not in text
            again = await client.call_tool("intro", {})
            assert "Warning:" not in str(again.content)

    asyncio.run(go())
