"""`python -m evals.retrieval --floor`: where the ``related`` flag threshold goes (a2kay-ba8o.60, a2kay-ba8o.63).

`find` marks a ``related`` row ``weak`` (and drops nothing) when the main reranker rates it under
``fuzzy.SETTINGS.related_floor``. This run turns the flag off, records the reranker's score for
every ``related`` row of every query, and labels each by the corpus's judgments: *true* is a
row the query grades 1 or more (an answer or context a reader would not mind), *noise* is a row
it grades 0 (a decoy or an entity it does not list). Then it prints each side's score
distribution, and for a range of thresholds how many true and how many noise rows it would flag weak.

The pick is the highest candidate that flags no answer row (grade 2 or 3) and at most 2%
of the true rows; the owner reads the table and sets ``Settings.related_floor`` by it. Measured on
the shipped queries (2026-11-12): 0.01 flags 79 of 188 true rows, 38 of them answers, and 94% of the
noise; 0.0005 flags 14 answers and 75% of the noise. No candidate is clean, so the owner chose to
flag and drop nothing. Real
models only: run it as `just eval retrieval --floor`, never in the gate (ADR 0067).
"""

from __future__ import annotations

import json
import statistics
from dataclasses import dataclass
from typing import TYPE_CHECKING

from evals.retrieval.metrics import ANSWER
from evals.retrieval.runner import evaluate

if TYPE_CHECKING:
    from collections.abc import Sequence
    from pathlib import Path

    from a2kay.services.search.fuzzy import Related
    from a2kay.services.search.index import SearchStore
    from evals.retrieval.runner import Query, QueryResult

#: Floors tried, P(relevant) of bge-reranker-v2-m3: a log-ish ladder over its useful range.
CANDIDATES = (0.0005, 0.001, 0.002, 0.005, 0.01, 0.02, 0.05, 0.1, 0.2, 0.3, 0.5)
#: The share of true rows a pick may drop.
TRUE_LOSS = 0.02


@dataclass(frozen=True)
class Scored:
    """One ``related`` row the main reranker scored: its grade for the query, and the score."""

    query: str
    ref: str
    grade: int
    score: float


def collect(queries: Sequence[Query], *, length: str = "short", base: Path | None = None, warm: bool = True) -> list[Scored]:
    """Run ``queries`` with the floor off and return every scored ``related`` row with its grade."""
    from a2kay.services.addressing import ref_of  # noqa: PLC0415 — after the knobs are set
    from a2kay.services.search import fuzzy  # noqa: PLC0415

    seen: dict[str, dict[str, float]] = {}
    real = fuzzy.rerank

    def recording(store: SearchStore, question: str, found: list[Related], answers: Sequence[str] = ()) -> list[Related]:
        out = real(store, question, found, answers)
        seen[question] = {ref_of(r.key): r.score for r in out if r.scored}
        return out

    was = fuzzy.SETTINGS.related_floor
    fuzzy.SETTINGS.related_floor = None
    fuzzy.rerank = recording
    try:
        report, _corpus = evaluate(queries, length=length, base=base, warm=warm)
    finally:
        fuzzy.rerank = real
        fuzzy.SETTINGS.related_floor = was
    return rows_of(report.results, seen)


def rows_of(results: Sequence[QueryResult], seen: dict[str, dict[str, float]]) -> list[Scored]:
    """The ``related`` rows of ``results`` that have a recorded score, labelled with their grades."""
    out: list[Scored] = []
    for r in results:
        scores = seen.get(r.text, {})
        out += [Scored(r.id, row.ref, row.grade, scores[row.ref]) for row in r.rows if row.match == "related" and row.ref in scores]
    return out


def pick(rows: Sequence[Scored]) -> float | None:
    """The highest candidate floor that drops no answer row and at most :data:`TRUE_LOSS` of the true rows."""
    true = [r for r in rows if r.grade >= 1]
    best: float | None = None
    for floor in CANDIDATES:
        lost_answers = sum(1 for r in rows if r.grade >= ANSWER and r.score < floor)
        lost_true = sum(1 for r in true if r.score < floor)
        if lost_answers == 0 and lost_true <= TRUE_LOSS * len(true):
            best = floor
    return best


def quantiles(values: Sequence[float]) -> str:
    if not values:
        return "n=0"
    qs = statistics.quantiles(values, n=20, method="inclusive") if len(values) > 1 else [values[0]] * 19
    return f"n={len(values)} min {min(values):.4f} p10 {qs[1]:.4f} p50 {qs[9]:.4f} p90 {qs[17]:.4f} max {max(values):.4f}"


def render(rows: Sequence[Scored]) -> str:
    true = [r for r in rows if r.grade >= 1]
    noise = [r for r in rows if r.grade == 0]
    lines = [
        "related-row floor: main reranker P(relevant), true (grade >= 1) vs noise (grade 0)",
        f"  true : {quantiles([r.score for r in true])}",
        f"  noise: {quantiles([r.score for r in noise])}",
        "  floor    true dropped   answers dropped   noise dropped",
    ]
    for floor in CANDIDATES:
        t = sum(1 for r in true if r.score < floor)
        a = sum(1 for r in rows if r.grade >= ANSWER and r.score < floor)
        n = sum(1 for r in noise if r.score < floor)
        lines.append(f"  {floor:<8} {t:>4}/{len(true):<8} {a:>6}            {n:>4}/{len(noise)}")
    chosen = pick(rows)
    lines.append(f"pick: {chosen}" if chosen is not None else "pick: none (no floor drops noise without losing answers)")
    return "\n".join(lines)


def run(queries: Sequence[Query], out_dir: Path, *, length: str = "short", base: Path | None = None) -> int:
    rows = collect(queries, length=length, base=base)
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "floor.json").write_text(json.dumps([r.__dict__ for r in rows], indent=1))
    text = render(rows)
    (out_dir / "floor.txt").write_text(text + "\n")
    print(text)  # noqa: T201 — the eval's report
    return 0
