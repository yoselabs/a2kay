"""The verbs the owner API mounts, pinned against a literal list (a2kay-qh19).

The API answers a browser with no token, and consent grants the owner private content with no prompt, so a verb added to it
reaches the vault from any page that gets past the host guard. A new read verb is added here on purpose, by the one who reads
what it returns."""

from __future__ import annotations

from typing import TYPE_CHECKING

from a2kay.mcp.server import owner_api
from tests.contracts._surface import components

if TYPE_CHECKING:
    from pathlib import Path

OWNER_API_VERBS = frozenset(
    {
        "admin_health",
        "admin_history_status",
        "admin_instance_info",
        "admin_job_status",
        "admin_list_jobs",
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


def test_the_owner_api_mounts_exactly_these_verbs(tmp_path: Path) -> None:
    _call, reads = owner_api(components(tmp_path))
    assert reads == OWNER_API_VERBS
