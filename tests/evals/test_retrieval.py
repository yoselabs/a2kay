"""The retrieval eval stays runnable: its corpus, its judgments, its baseline, and its runner on 5 queries.

The eval itself (`evals/retrieval/`, `just eval retrieval`) loads the embedding model and is
never part of `just check` (ADR 0067). This runs cold — keyword ranking, no model — so it costs
seconds.
"""

from __future__ import annotations

import json
import re
from collections import Counter
from typing import TYPE_CHECKING

import pytest

from evals.retrieval import Corpus, build_eval_vault
from evals.retrieval.filler import LAST_DAY, RESERVED
from evals.retrieval.runner import (
    BASELINE,
    CATEGORIES,
    Query,
    Report,
    Summary,
    against_baseline,
    evaluate,
    load_queries,
    ndcg_at,
    recall_at,
    reciprocal_rank,
)
from tests.coldvault import tree_hash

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


def _report(n: int, *, warm: bool = True, ndcg10: float = 0.9, rerank: str | None = "bge") -> Report:
    return Report({"warm": warm, "settings": {"rerank": rerank}}, Summary(n, ndcg10, 0.95, 0.9, 1.0, 2.0), {}, [])


@pytest.mark.parametrize(
    ("report", "expected"),
    [
        (_report(108, ndcg10=0.9), "nDCG@10 0.880 -> 0.900 (+0.020)"),
        (_report(108, ndcg10=0.85), "nDCG@10 0.880 -> 0.850 (-0.030)"),
        (_report(5), None),  # a subset of the queries is another experiment
        (_report(108, warm=False), None),  # so is a cold run against a warm baseline
        (_report(108, rerank=None), None),  # and a run without the reranker against one with it
    ],
)
def test_a_run_is_compared_with_its_baseline(tmp_path: Path, report: Report, expected: str | None) -> None:
    recorded = {
        "meta": {"warm": True, "git_sha": "abc1234", "settings": {"rerank": "bge"}},
        "overall": {"n": 108, "ndcg10": 0.88, "recall20": 0.95, "mrr": 0.9},
    }
    baseline = tmp_path / "baseline.json"
    baseline.write_text(json.dumps(recorded), encoding="utf-8")
    line = against_baseline(report, baseline)
    if expected is None:
        assert line is None
    else:
        assert line is not None
        assert line.startswith("vs baseline (abc1234): ")
        assert expected in line


def test_the_recorded_baseline_is_a_full_warm_run() -> None:
    recorded = json.loads(BASELINE.read_text(encoding="utf-8"))
    assert recorded["meta"]["warm"] is True
    assert recorded["overall"]["n"] == len(load_queries()), "a change to the queries re-records the baseline"
