"""Rules of `a2kay.mcp.server` that one call decides."""

from __future__ import annotations

from typing import TYPE_CHECKING

from tests._verbs import verbs_of

if TYPE_CHECKING:
    from a2kay.app import Components


#: Every verb the owner API answers (ADR 0078). A verb's read-only hint is what puts it here, and a hint is
#: a decorator argument anyone can set: a new verb on this list is a deliberate edit (a2kay-qh19, review F4).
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
