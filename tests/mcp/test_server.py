"""Rules of `a2kay.mcp.server` that one call decides."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from a2kay.mcp.server import _listed, owner_api

if TYPE_CHECKING:
    from a2kay.app import Components


@pytest.mark.parametrize(
    ("texts", "expected"),
    [
        ([], {"items": []}),
        (['[{"name": "a"}]'], {"items": [{"name": "a"}]}),
        (["[]"], {"items": []}),
        (["not json"], {"text": ["not json"]}),
        (['{"a": 1}'], {"text": ['{"a": 1}']}),
        (["[1]", "[2]"], {"text": ["[1]", "[2]"]}),
    ],
)
def test_a_list_verbs_text_reply_becomes_the_items_of_a_page(texts: list[str], expected: dict[str, object]) -> None:
    assert _listed(texts) == expected


#: Every verb the owner API answers (ADR 0078). A verb's read-only hint is what puts it here, and a hint is
#: a decorator argument anyone can set: a new verb on this list is a deliberate edit (a2kay-qh19, review F4).
_OWNER_API_VERBS = frozenset(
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


def test_the_owner_api_answers_only_the_listed_reads(components: Components) -> None:
    _call, names = owner_api(components)
    assert names == _OWNER_API_VERBS
