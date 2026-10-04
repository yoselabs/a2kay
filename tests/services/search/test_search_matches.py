"""Tiered search over a fictional corpus (search-matches, 03-search §5).

Ids and dates match whole (grep -w), quoted phrases match as phrases, every word must
occur somewhere in the entity, one hit comes back per entity with `match` and `hits`,
`total` is exact, and an identifier-only query never touches the embedding model.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from a2kay.core.schema import EntityType
from a2kay.services.search import embed
from a2kay.services.search.index import SearchStore
from a2kay.services.search.query import search

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path

pytestmark = pytest.mark.model

_TYPES = ("research", "project", "call", "decision")


def _schemas() -> dict[str, EntityType]:
    return {t: EntityType(name=t, file_pattern=f"{t.title()}s/{{id}}.md") for t in _TYPES}


def _entity(v: Path, type_: str, id_: str, title: str, body: str) -> None:
    path = v / f"{type_.title()}s" / f"{id_}.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"---\ntype: {type_}\nid: {id_}\ntitle: {title}\n---\n{body}", encoding="utf-8")


def _corpus(v: Path) -> None:
    _entity(
        v,
        "research",
        "326",
        "Agent factory landscape",
        "# Survey\nR189 notes. Round 12 of the survey. Fabrikam and Contoso compared.\n"
        "# Ledger\nC22 sized M. Status supported since 2026-09-14.\n",
    )
    _entity(v, "research", "189", "Vector stores compared", "# Engines\nWe looked at three engines in 2026-07.\n")
    _entity(v, "project", "9", "Genotype rows", "# Rows\nrs1805009 AG\nrs1801133 CT\n")
    _entity(v, "project", "155", "Email concierge", "# Notes\nThe consumer of the factory. See P160 notes.\n")
    _entity(v, "decision", "40", "Flat inbox", "# Decision\nDecided to keep the inbox flat. Round twelve of review.\n")
    sections = "".join(f"# Part {n}\nTailspin pricing, round {n}.\n" for n in range(5))
    _entity(v, "call", "1", "Tailspin pricing", sections)
    for n in range(2, 32):
        _entity(v, "call", str(n), f"Sync {n}", f"# Notes\nA routine sync; Northwind came up once (call {n}).\n")


@pytest.fixture(scope="module")
def store(tmp_path_factory: pytest.TempPathFactory) -> Iterator[SearchStore]:
    base = tmp_path_factory.mktemp("matches")
    v = base / "vault"
    _corpus(v)
    s = SearchStore.open(base / "search.duckdb")
    s.build(v, _schemas())
    s.embed_pending()  # warm, as serve's search-warm leaves it: the dense half has vectors
    yield s
    s.close()


@pytest.fixture(scope="module")
def cold_store(tmp_path_factory: pytest.TempPathFactory) -> Iterator[SearchStore]:
    """Built lexically, nothing embedded yet: serve before search-warm has filled vectors."""
    base = tmp_path_factory.mktemp("matches-cold")
    v = base / "vault"
    _corpus(v)
    s = SearchStore.open(base / "search.duckdb")
    s.build(v, _schemas())
    yield s
    s.close()


@pytest.fixture
def no_embedder(monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse(_text: str) -> list[float]:
        msg = "an identifier-only query must not embed"
        raise AssertionError(msg)

    monkeypatch.setattr(embed, "embed_query", refuse)


def _refs(store: SearchStore, query: str, **kwargs: object) -> list[str | None]:
    return [h.node_uri for h in search(store, query, **kwargs).hits]  # type: ignore[arg-type]


def _uri(ref: str) -> str:
    return f"kay://entity/{ref}"


@pytest.mark.usefixtures("no_embedder")
def test_an_id_matches_whole_and_never_a_genotype_row(store: SearchStore) -> None:
    assert _refs(store, "R189") == [_uri("research/326")]


@pytest.mark.usefixtures("no_embedder")
def test_an_id_prefix_is_not_a_match(store: SearchStore) -> None:
    assert _refs(store, "R18") == []
    assert _refs(store, "rs180") == []
    assert _refs(store, "rs1805009") == [_uri("project/9")]


@pytest.mark.usefixtures("no_embedder")
def test_a_month_matches_its_days_and_not_another_month(store: SearchStore) -> None:
    assert _refs(store, "2026-09") == [_uri("research/326")]
    assert _refs(store, "2026-07") == [_uri("research/189")]


@pytest.mark.usefixtures("no_embedder")
def test_a_quoted_phrase_matches_as_a_phrase(store: SearchStore) -> None:
    assert _refs(store, '"round 12"') == [_uri("research/326")]  # not "round twelve"


def test_every_word_must_occur_somewhere_in_the_entity(store: SearchStore) -> None:
    # "Fabrikam" and "supported" sit in different sections (chunks) of research/326.
    result = search(store, "Fabrikam supported")
    assert [h.node_uri for h in result.hits if h.match == "text"] == [_uri("research/326")]


def test_one_hit_per_entity_with_its_passage_count(store: SearchStore) -> None:
    result = search(store, "Tailspin pricing", limit=8)
    text = [h for h in result.hits if h.match == "text"]
    assert [h.node_uri for h in text] == [_uri("call/1")]
    assert text[0].hits is not None
    assert text[0].hits >= 5  # five sections each say it, plus the title
    assert result.total == 1


def test_limit_counts_entities_and_total_is_exact_beyond_twenty(store: SearchStore) -> None:
    result = search(store, "Northwind routine", limit=50)
    refs = [h.node_uri for h in result.hits]
    assert len(refs) == 30
    assert len(set(refs)) == 30
    assert result.total == 30
    page = search(store, "Northwind routine", limit=3)
    assert len(page.hits) == 3
    assert page.total == 30


def test_kinds_filter_applies_before_counting(store: SearchStore) -> None:
    assert search(store, "factory", kinds=["project"]).total == 1
    assert _refs(store, "factory", kinds=["project"])[0] == _uri("project/155")


def test_words_with_no_text_match_fall_back_to_a_labelled_related_tail(store: SearchStore) -> None:
    result = search(store, "vector databases compared quokka", limit=5)
    assert result.total == 0
    assert result.hits
    assert {h.match for h in result.hits} == {"related"}


def test_related_tail_is_omitted_when_text_hits_exist(store: SearchStore) -> None:
    result = search(store, "Fabrikam", limit=8)
    assert {h.match for h in result.hits} == {"text"}


def test_related_after_text_is_available_as_a_policy(store: SearchStore) -> None:
    result = search(store, "Fabrikam", limit=8, related="after")
    assert result.hits[0].match == "text"
    assert "related" in {h.match for h in result.hits}
    assert result.total == 1  # related is never counted


def test_stopwords_in_a_query_do_not_block_the_and(store: SearchStore) -> None:
    assert _refs(store, "the survey of Fabrikam")[0] == _uri("research/326")


def test_lex_mode_is_an_or_query_for_more_like_this(store: SearchStore) -> None:
    hits = search(store, "Fabrikam quokka zebra", mode="lex").hits
    assert [h.node_uri for h in hits] == [_uri("research/326")]
    assert hits[0].match is None
    assert hits[0].score > 0


def test_an_index_built_with_the_old_tokenizer_is_rebuilt_on_read(tmp_path: Path) -> None:
    v = tmp_path / "vault"
    _corpus(v)
    s = SearchStore.open(tmp_path / "search.duckdb")
    s.build(v, _schemas())
    s._conn.execute("PRAGMA create_fts_index('search_chunks','cid','body', overwrite=1)")  # today's defaults
    s._conn.execute("DELETE FROM search_meta WHERE key = 'fts_version'")
    assert s._fts_is_dirty() is True
    assert [h.node_uri for h in search(s, "R189").hits] == [_uri("research/326")]
    s.close()


def test_a_word_query_on_an_unembedded_index_keeps_its_tiers_without_the_model(cold_store: SearchStore, no_embedder: None) -> None:
    """search-cold-start: until a chunk is embedded nothing loads the model, and the tiers hold."""
    result = search(cold_store, "Fabrikam")
    assert [(h.node_uri, h.match) for h in result.hits] == [("kay://entity/research/326", "text")]
    assert result.total == 1


def test_related_on_an_unembedded_index_is_keyword_only(cold_store: SearchStore, no_embedder: None) -> None:
    """No text match and no vectors: the related tier is the any-word BM25 leg alone."""
    result = search(cold_store, "Northwind fabrikamx")
    assert result.total == 0
    assert result.hits
    assert {h.match for h in result.hits} == {"related"}
