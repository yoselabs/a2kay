"""Excerpt rules of ADR 0065 (``services/excerpts.py``): the forms of ``at`` and the quote match. The write
path and the doctor are the scenarios of ``log_an_observation.feature``, ``record_a_decision.feature`` and
``check_vault_health.feature``; these pin the edges of the two pure rules."""

from __future__ import annotations

import pytest

from a2kay.services.excerpts import at_error, quote_in


@pytest.mark.parametrize("at", ["0:04", "12:59", "1:02:33", "0:00:00", "#1", "#128", "p.3", "p.14"])
def test_a_position_in_a_known_form_reads(at: str) -> None:
    assert at_error(at) is None


@pytest.mark.parametrize(
    "at", ["", "12", "12 minutes", "25:61:00", "1:60", "1:2:3", "#", "#0x", "#-1", "p.", "p.x", "page 3", "P.3", "p. 3"]
)
def test_a_position_in_no_known_form_is_refused_naming_the_forms(at: str) -> None:
    reason = at_error(at)
    assert reason is not None
    assert all(form in reason for form in ("H:MM:SS", "M:SS", "#n", "p.n"))


@pytest.mark.parametrize(
    ("quote", "text", "found"),
    [
        ("gauge 3 reads", "Gauge 3 reads forty", True),
        ("GAUGE   3\nreads", "gauge 3 reads forty", True),
        ("reads forty", "Gauge 3 reads\nforty centimetres", True),
        ("reads fifty", "Gauge 3 reads forty", False),
        ("anything", "", False),
        ("  ", "text", True),
    ],
)
def test_a_quote_is_found_ignoring_case_and_whitespace(quote: str, text: str, found: bool) -> None:
    assert quote_in(quote, text) is found
