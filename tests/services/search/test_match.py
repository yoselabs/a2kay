"""Query parsing for search tiers (search-matches): words, exact terms, identifier routing.

Pure, no model, no store.
"""

from __future__ import annotations

import re
import sqlite3

import pytest

from a2kay.services.search.match import FTS_TOKENIZE, boundary_pattern, fts_terms, is_identifier_token, parse


@pytest.mark.parametrize(
    "token",
    ["R189", "2026-09", "rs1805009", "call/2026-08-01", "C22", "v2", "a_b", "e.g", "host:port"],
)
def test_identifier_tokens(token: str) -> None:
    assert is_identifier_token(token)


@pytest.mark.parametrize("token", ["Fabrikam", "rounds", "robin's", "integration"])
def test_plain_words_are_not_identifiers(token: str) -> None:
    assert not is_identifier_token(token)


def test_parse_splits_words_ids_and_phrases() -> None:
    q = parse('"Robin Vale" Contoso R189, pricing?')
    assert q.words == ("Contoso", "pricing")
    assert q.exact == ("Robin Vale", "R189")
    assert q.is_identifier is False


def test_identifier_only_query_routes_exact() -> None:
    assert parse("R189").is_identifier is True
    assert parse("2026-09 C22").is_identifier is True
    assert parse('"round 12"').is_identifier is True  # an all-quoted query is exact too


def test_a_word_makes_the_query_not_identifier_only() -> None:
    assert parse("R189 agent").is_identifier is False


def test_empty_and_punctuation_only_queries_parse_to_nothing() -> None:
    assert parse("").is_empty
    assert parse(' - , "" ').is_empty


def test_unclosed_quote_is_a_word_boundary_not_a_phrase() -> None:
    q = parse('"Robin Vale')
    assert q.words == ("Robin", "Vale")
    assert q.exact == ()


@pytest.mark.parametrize(
    ("term", "text", "hit"),
    [
        ("R189", "see R189 notes", True),
        ("R189", "see r189.", True),
        ("R18", "see R189 notes", False),
        ("rs180", "rs1805009 AG", False),
        ("2026-09", "drawn 2026-09-14", True),  # grep -w: a prefix date matches a full date
        ("2026-09", "drawn 2026-07-14", False),
        ("Robin Vale", "with Robin\n  Vale today", True),
        ("round 12", "round twelve", False),
        ("round 12", "Round 12 of the survey", True),
    ],
)
def test_boundary_pattern_is_grep_w(term: str, text: str, hit: bool) -> None:
    assert bool(re.search(boundary_pattern(term), text)) is hit


def test_fts_terms_mirror_the_index_tokenizer() -> None:
    stop = frozenset({"with", "the", "s"})
    assert fts_terms("call/2026-08-01", stop) == ["call", "2026", "08", "01"]
    assert fts_terms("Robin's call with Acme", stop) == ["robin", "call", "acme"]
    assert fts_terms("the", stop) == []


@pytest.mark.parametrize("text", ["R189 rs1805009 2026-09-14 call/2026-08-01 a_b e.g", "Café naïve résumé x-ray v2.0"])
def test_fts_terms_cut_text_where_the_fts5_tokenizer_does(text: str) -> None:
    """Before stemming, a query's terms are the index's terms: ids and dates stay whole, accents fold."""
    con = sqlite3.connect(":memory:")
    con.execute(f"CREATE VIRTUAL TABLE f USING fts5(b, tokenize='{FTS_TOKENIZE.removeprefix('porter ')}')")
    con.execute("CREATE VIRTUAL TABLE v USING fts5vocab(f, 'instance')")
    con.execute("INSERT INTO f VALUES (?)", [text])
    assert [r[0] for r in con.execute("SELECT term FROM v ORDER BY offset")] == fts_terms(text, ())
