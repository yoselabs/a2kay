"""The retrieval eval stays runnable: its corpus, its judgments, and its runner on 5 queries.

The full run (`just eval-retrieval`) loads the embedding model and is not part of
`just check`. This runs cold — keyword ranking, no model — so it costs seconds.
"""

from __future__ import annotations

import re
from collections import Counter
from typing import TYPE_CHECKING

from tests.coldvault import tree_hash
from tests.retrieval_eval import Corpus, build_eval_vault
from tests.retrieval_eval.filler import LAST_DAY, RESERVED
from tests.retrieval_eval.runner import CATEGORIES, Query, evaluate, load_queries, ndcg_at, recall_at, reciprocal_rank

if TYPE_CHECKING:
    from pathlib import Path

_KINDS = {"project", "research", "assessment", "decision", "conversation", "journal", "inbox", "person", "org"}
_TOKEN = re.compile(r"[^\W_]+")


def test_corpus_is_seeded_sized_and_fictional_in_shape(tmp_path: Path) -> None:
    first = build_eval_vault(tmp_path / "a")
    build_eval_vault(tmp_path / "b")
    assert tree_hash(tmp_path / "a") == tree_hash(tmp_path / "b")  # judgments name refs: same seed, same tree
    assert 300 <= len(first.entities) <= 600
    assert {e.type for e in first.entities.values()} == _KINDS
    dated = [str(e.fields.get(k))[:10] for e in first.filler for k in ("date", "started_at", "arrived_at") if k in e.fields]
    assert dated
    assert max(dated) <= LAST_DAY.isoformat(), "the last days belong to the anchors (recency queries)"
    cyrillic = sum(1 for e in first.anchors if re.search("[Ѐ-ӿ]", e.body))
    assert cyrillic >= 20, "the corpus must be bilingual"


def test_filler_never_holds_an_anchor_topic(tmp_path: Path) -> None:
    """An unjudged entity counts as irrelevant, so filler must not be an answer."""
    corpus = build_eval_vault(tmp_path)
    for entity in corpus.filler:
        for token in _TOKEN.findall(f"{entity.title} {entity.body}".lower()):
            hit = next((stem for stem in RESERVED if token.startswith(stem)), None)
            assert hit is None, f"{entity.ref}: {token!r} starts with reserved {hit!r}"


def test_judgments_are_complete_and_resolve(tmp_path: Path) -> None:
    corpus = build_eval_vault(tmp_path)
    queries = load_queries()
    assert 80 <= len(queries) <= 120
    assert len({q.id for q in queries}) == len(queries)
    assert set(Counter(q.category for q in queries)) == set(CATEGORIES)
    assert {q.lang for q in queries} == {"en", "ru"}
    for q in queries:
        assert q.text.strip(), q.id
        keys = [j.key for j in q.judgments]
        assert len(set(keys)) == len(keys), f"{q.id} judges an entity twice"
        for j in q.judgments:
            assert j.key in corpus.entities and corpus.entities[j.key].anchor, f"{q.id}: unknown anchor {j.key}"
            assert 0 <= j.grade <= 3, q.id
            assert j.reason.strip(), f"{q.id}/{j.key} has no reason"
        assert any(j.grade >= 2 for j in q.judgments), f"{q.id} has no answer"


def test_multihop_answers_follow_the_links(tmp_path: Path) -> None:
    """A `derive` query's grade-3 set is exactly the link walk it names."""
    corpus = build_eval_vault(tmp_path)
    derived = [q for q in load_queries() if q.derive]
    assert derived
    for q in derived:
        assert {j.key for j in q.judgments if j.grade == 3} == _walk(corpus, q), q.id


def _walk(corpus: Corpus, q: Query) -> set[str]:
    spec = q.derive or {}
    target = f"[[{corpus.ref(spec['of'])}]]"
    homes: set[str] = set()
    for e in corpus.anchors:
        if e.type != "project":
            continue
        if spec["via"] == "owner" and any(s.get("person") == target and s.get("role") == "owner" for s in e.fields.get("stakeholders", [])):
            homes.add(e.key)
        if spec["via"] == "client" and e.fields.get("client") == target:
            homes.add(e.key)
    return {e.key for e in corpus.anchors if e.type == spec["kind"] and e.parent in homes}


def test_metrics() -> None:
    grades = {"a": 3, "b": 2, "c": 1}
    assert ndcg_at(["a", "b", "c"], grades) == 1.0
    assert ndcg_at(["x", "y"], grades) == 0.0
    assert 0 < ndcg_at(["c", "b", "a"], grades) < 1
    assert recall_at(["x", "b"], grades) == 0.5  # the answer set is grade >= 2
    assert reciprocal_rank(["c", "x", "b"], grades) == 1 / 3


def test_runner_runs_five_queries_cold(tmp_path: Path) -> None:
    by_id = {q.id: q for q in load_queries()}
    picked = [by_id[i] for i in ("e04", "p02", "k07", "x07", "c05")]
    report, corpus = evaluate(picked, warm=False, base=tmp_path)
    assert [r.id for r in report.results] == ["e04", "p02", "k07", "x07", "c05"]
    assert report.meta["warm"] is False
    first = report.results[0]
    assert first.rows[0].ref == corpus.ref("proj-pricing")
    assert first.mrr == 1.0
    assert all(r.latency_ms > 0 for r in report.results)
    md = report.to_markdown(corpus)
    assert "cold (keyword only" in md
    assert "| **overall** | 5 |" in md
