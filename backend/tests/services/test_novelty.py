"""The ranking of a create's near matches (``services/search/novelty.py``, ADR 0055). The candidates a create
returns, and the warnings, are the scenarios of ``tests/usecases/entities/log_an_observation.feature``."""

from __future__ import annotations

from a2kay.services.search.novelty import MAX_CANDIDATES, rank


def test_the_better_of_the_title_overlap_and_the_text_tier_ranks_a_candidate_best_first() -> None:
    pool: dict[str, tuple[str | None, set[str]]] = {
        "kay://entity/observation/a": ("Gauge 3 reads 40 cm high", {"attributed_to"}),
        "kay://entity/observation/b": ("Crane stalled at berth four", {"parent"}),
        "kay://entity/observation/c": ("Tide log missing", {"about"}),
    }
    ranked = rank("Gauge 3 reads 41 cm high", pool, {"kay://entity/observation/b": 0.9})
    assert [(uri.rsplit("/", 1)[1], match) for uri, _score, match in ranked] == [("b", "text"), ("a", "name")]


def test_at_most_five_candidates_and_none_that_matches_neither_way() -> None:
    pool: dict[str, tuple[str | None, set[str]]] = {
        f"kay://entity/observation/{n}": (f"Gauge {n} reads high", {"parent"}) for n in range(9)
    }
    pool["kay://entity/observation/x"] = ("Crane stalled", {"parent"})
    ranked = rank("Gauge reads high", pool, {})
    assert len(ranked) == MAX_CANDIDATES
    assert all(not uri.endswith("/x") for uri, _, _ in ranked)
