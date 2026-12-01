"""``/healthz`` ``search.coverage`` is a contract an operator's dashboard reads (ADR 0073, a2kay-6x01.35.5).

Its keys are pinned here as literals: a rename or a dropped key must change this file in the same commit. It is always
present and always this shape, zeroed (0%, never 100%) until the first count.
"""

from __future__ import annotations

from a2kay.services.search import embed
from a2kay.services.search import warm as search_warm
from a2kay.transport.healthz import healthz_body
from a2kay.transport.readiness import Readiness

KEYS = ["total", "embedded", "pending", "skipped", "percent", "pass", "batch_in_flight", "last_batch_at", "last_query"]
LAST_QUERY_KEYS = ["wait_ms", "run_ms", "behind_batch"]


def test_the_coverage_keys_are_pinned() -> None:
    assert list(search_warm.COVERAGE_KEYS) == KEYS
    coverage = search_warm.status([])["coverage"]
    assert list(coverage) == KEYS  # type: ignore[call-overload]
    assert coverage["pass"] == "waiting"  # type: ignore[index]
    assert coverage["percent"] == 0  # type: ignore[index]


def test_a_query_adds_its_timing_under_last_query_and_nothing_else() -> None:
    embed.embed_query("what did Robin Vale decide")

    coverage = search_warm.status([])["coverage"]

    assert list(coverage["last_query"]) == LAST_QUERY_KEYS  # type: ignore[index,call-overload]
    assert list(coverage) == KEYS  # type: ignore[call-overload]


def test_the_healthz_body_carries_it_under_search_even_before_ready() -> None:
    readiness = Readiness()

    status, body = healthz_body(readiness, "x", lambda: {"search": search_warm.status([])})

    assert status == 503
    assert list(body["search"]["coverage"]) == KEYS  # type: ignore[index,call-overload]
