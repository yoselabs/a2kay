"""Run `queries.yml` through `find(text=...)` over the eval vault and score the ranking.

Each query is one call of the `find` verb (`GraphRouter.query`), in-process, as an agent's
`find` reaches it. Metrics, per query and then averaged per category and overall:

- **nDCG@10** — gain `2**grade - 1`, log2 discount, normalized by the ideal ordering of
  every judged entity.
- **Recall@20** — share of the answer set (grade >= 2) in the first 20 rows.
- **MRR** — 1 / rank of the first answer (grade >= 2) in the first 20 rows, else 0.

`warm=True` embeds every chunk first (the served state once search-warm has drained), so
the text tier is fused with cosine and the related tier has a vector leg. `warm=False`
is the cold index: keyword only, no model load — what the smoke test runs.
"""

from __future__ import annotations

import asyncio
import json
import math
import os
import resource
import statistics
import subprocess
import sys
import tempfile
import time
from contextlib import contextmanager
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any

from ruamel.yaml import YAML

from a2kay.app import build_components
from a2kay.services.search import embed, fuzzy, rerank
from evals.retrieval import Corpus, build_eval_vault
from tests._vault import init_plugin_vault

if TYPE_CHECKING:
    from collections.abc import Generator, Sequence

    from a2kay.app import Components

QUERIES = Path(__file__).with_name("queries.yml")
#: The recorded run every change is compared with (`baseline.md` beside it says how it was made).
BASELINE = Path(__file__).with_name("baseline.json")
#: The recorded run of each corpus (`--corpus long` is compared with its own, never with the short one's).
BASELINES = {"short": BASELINE, "long": Path(__file__).with_name("baseline-long.json")}
CATEGORIES = (
    "exact_id",
    "exact_phrase",
    "keyword",
    "paraphrase",
    "crosslingual",
    "name_script",
    "fuzzy_decision",
    "multihop",
    "recency",
    "decoy",
)
ANSWER = 2  #: a grade at or above this is part of the answer set
NDCG_K = 10
RECALL_K = 20
_INSTANCE = "kay-eval"


@dataclass(frozen=True)
class Judgment:
    key: str
    grade: int
    reason: str


@dataclass(frozen=True)
class Query:
    id: str
    category: str
    lang: str
    text: str
    judgments: tuple[Judgment, ...]
    derive: dict[str, str] | None = None
    #: Other phrasings a calling agent would write for the same question (fictional);
    #: sent beside `text` as a list only when the run asks for them.
    alt_phrasings: tuple[str, ...] = ()

    def grades(self, corpus: Corpus) -> dict[str, int]:
        """Grade by ref; anything not listed is 0."""
        return {corpus.ref(j.key): j.grade for j in self.judgments}


def load_queries(path: Path = QUERIES) -> list[Query]:
    data = YAML(typ="safe").load(path.read_text(encoding="utf-8"))
    return [
        Query(
            id=str(q["id"]),
            category=str(q["category"]),
            lang=str(q["lang"]),
            text=str(q["text"]),
            judgments=tuple(Judgment(str(j["key"]), int(j["grade"]), str(j["reason"])) for j in q["judgments"]),
            derive=dict(q["derive"]) if q.get("derive") else None,
            alt_phrasings=tuple(str(a) for a in q.get("alt_phrasings") or ()),
        )
        for q in data
    ]


# --- metrics -----------------------------------------------------------------------


def dcg(grades: Sequence[int]) -> float:
    return sum((2**g - 1) / math.log2(rank + 2) for rank, g in enumerate(grades))


def ndcg_at(ranked: Sequence[str], grades: dict[str, int], k: int = NDCG_K) -> float:
    ideal = dcg(sorted(grades.values(), reverse=True)[:k])
    return 0.0 if ideal == 0 else dcg([grades.get(r, 0) for r in ranked[:k]]) / ideal


def recall_at(ranked: Sequence[str], grades: dict[str, int], k: int = RECALL_K) -> float:
    answers = {r for r, g in grades.items() if g >= ANSWER}
    return 0.0 if not answers else len(answers & set(ranked[:k])) / len(answers)


def reciprocal_rank(ranked: Sequence[str], grades: dict[str, int], k: int = RECALL_K) -> float:
    for rank, ref in enumerate(ranked[:k], start=1):
        if grades.get(ref, 0) >= ANSWER:
            return 1.0 / rank
    return 0.0


def percentile(values: Sequence[float], pct: float) -> float:
    ordered = sorted(values)
    if not ordered:
        return 0.0
    index = min(len(ordered) - 1, max(0, math.ceil(pct / 100 * len(ordered)) - 1))
    return ordered[index]


# --- the vault -----------------------------------------------------------------------


@dataclass
class EvalVault:
    """The eval corpus on disk, opened, its search index built (and embedded when warm)."""

    corpus: Corpus
    components: Components
    root: Path
    chunks: int
    warm: bool
    #: The corpus name (`LENGTHS`) and the characters of every chunk the index holds.
    length: str = "short"
    chunk_chars: list[int] = field(default_factory=list)


def open_eval_vault(base: Path, *, warm: bool, length: str = "short") -> EvalVault:
    vault, config = base / "vault", base / "config"
    init_plugin_vault(_INSTANCE, vault_root=vault, config_root=config, plugin="numbered")
    corpus = build_eval_vault(vault, length=length)
    components = build_components(_INSTANCE, vault_root=vault, config_root=config)
    stats = components.search.build(vault, components.ontology.schemas)
    if warm:
        components.search.embed_pending()
    sizes = [len(row[0]) for row in components.search._rows("SELECT body FROM search_chunks", [])]  # noqa: SLF001 — the eval reads what the index holds
    return EvalVault(corpus, components, vault, stats.chunks, warm, length, sizes)


@dataclass
class Row:
    ref: str
    match: str | None
    grade: int


@dataclass
class QueryResult:
    id: str
    category: str
    lang: str
    text: str
    rows: list[Row]
    ndcg10: float
    recall20: float
    mrr: float
    latency_ms: float
    missing: list[str] = field(default_factory=list)
    #: The reranker's calls in this find: (model, the characters of each passage it was handed).
    rerank_calls: list[tuple[str, list[int]]] = field(default_factory=list)


def run_queries(ev: EvalVault, queries: Sequence[Query], *, limit: int = RECALL_K, phrasings: bool = False) -> list[QueryResult]:
    """One `find(text=...)` per query, timed; the verb is the one `find` serves.

    With ``phrasings``, a query that carries ``alt_phrasings`` is sent as the list
    ``[text, *alt_phrasings]``, as a calling agent that rewrote it would.
    """
    router = ev.components.graph_router
    calls: list[tuple[str, list[int]]] = []
    real_score = rerank.score

    def _counting(question: str, passages: Sequence[str], model: str = rerank.DEFAULT) -> list[float]:
        calls.append((model, [len(p) for p in passages]))
        return real_score(question, passages, model)

    async def _all() -> list[QueryResult]:
        await router.query(text="warm-up query", limit=1)  # first-call costs stay out of the timings
        out: list[QueryResult] = []
        for q in queries:
            calls.clear()
            started = time.perf_counter()
            text: str | list[str] = [q.text, *q.alt_phrasings] if phrasings and q.alt_phrasings else q.text
            page = await router.query(text=text, limit=limit)
            elapsed = (time.perf_counter() - started) * 1000
            grades = q.grades(ev.corpus)
            ranked = [row.ref for row in page.items]
            rows = [Row(row.ref, row.match, grades.get(row.ref, 0)) for row in page.items]
            missing = [r for r, g in grades.items() if g >= ANSWER and r not in ranked]
            out.append(
                QueryResult(
                    id=q.id,
                    category=q.category,
                    lang=q.lang,
                    text=q.text,
                    rows=rows,
                    ndcg10=ndcg_at(ranked, grades),
                    recall20=recall_at(ranked, grades),
                    mrr=reciprocal_rank(ranked, grades),
                    latency_ms=elapsed,
                    missing=missing,
                    rerank_calls=list(calls),
                )
            )
        return out

    rerank.score = _counting  # type: ignore[assignment] — counts what `fuzzy.rerank` hands the models; scores unchanged
    try:
        return asyncio.run(_all())
    finally:
        rerank.score = real_score


# --- the report ----------------------------------------------------------------------


@dataclass
class Summary:
    n: int
    ndcg10: float
    recall20: float
    mrr: float
    p50_ms: float
    p95_ms: float


def summarize(results: Sequence[QueryResult]) -> Summary:
    lat = [r.latency_ms for r in results]
    return Summary(
        n=len(results),
        ndcg10=statistics.fmean(r.ndcg10 for r in results) if results else 0.0,
        recall20=statistics.fmean(r.recall20 for r in results) if results else 0.0,
        mrr=statistics.fmean(r.mrr for r in results) if results else 0.0,
        p50_ms=percentile(lat, 50),
        p95_ms=percentile(lat, 95),
    )


@dataclass
class Report:
    meta: dict[str, Any]
    overall: Summary
    by_category: dict[str, Summary]
    results: list[QueryResult]
    #: Per query language; English is the headline (most of the content is English).
    by_lang: dict[str, Summary] = field(default_factory=dict)
    #: Per category over English queries only: the table a change is judged by.
    by_category_en: dict[str, Summary] = field(default_factory=dict)

    def to_json(self) -> str:
        return json.dumps(asdict(self), ensure_ascii=False, indent=2)

    def worst(self, n: int = 10) -> list[QueryResult]:
        return sorted(self.results, key=lambda r: (r.ndcg10, r.recall20, r.id))[:n]

    def to_markdown(self, corpus: Corpus, *, worst: int = 10) -> str:
        titles = {e.ref: e.title for e in corpus.entities.values()}
        m = self.meta
        lines = [
            "# Retrieval eval report",
            "",
            f"- Mode: **{'warm (BM25 + embeddings)' if m['warm'] else 'cold (keyword only, no embeddings)'}**",
            f"- Commit: `{m['git_sha']}` · embedding model: `{m['model']}`",
            (
                f"- Corpus: **{m.get('corpus', 'short')}**, {m['entities']} entities ({m['anchors']} anchors, {m['filler']} filler),"
                f" {m['chunks']} chunks"
            ),
            *_length_lines(m),
            f"- Queries: {self.overall.n} · total runtime {m['runtime_s']:.1f} s (vault build {m['setup_s']:.1f} s)",
            f"- Metrics: nDCG@{NDCG_K} (gain 2^g-1), Recall@{RECALL_K} and MRR over the answer set (grade >= {ANSWER})",
            "",
            "## By category",
            "",
            "| category | n | nDCG@10 | Recall@20 | MRR | p50 ms | p95 ms |",
            "|---|---:|---:|---:|---:|---:|---:|",
        ]
        for name, s in [*self.by_category.items(), ("**overall**", self.overall)]:
            lines.append(_summary_row(name, s))
        if self.by_lang:
            lines += ["", "## By query language", "", *_TABLE_HEAD]
            lines += [_summary_row(name, s) for name, s in self.by_lang.items()]
        if self.by_category_en:
            lines += ["", "## By category, English queries only (the headline)", "", *_TABLE_HEAD]
            lines += [_summary_row(name, s) for name, s in self.by_category_en.items()]
        lines += ["", f"## The {worst} worst queries (by nDCG@10)", ""]
        shown = self.worst(worst)
        for r in shown:
            lines += _query_block(r, titles)
        # The overall worst can all be one category; the worst of every other one shows
        # what fails there too.
        rest = [self.worst_of(c) for c in self.by_category if c not in {r.category for r in shown}]
        if rest:
            lines += ["## The worst query of every other category", ""]
            for r in rest:
                lines += _query_block(r, titles)
        return "\n".join(lines) + "\n"

    def worst_of(self, category: str) -> QueryResult:
        return min((r for r in self.results if r.category == category), key=lambda r: (r.ndcg10, r.recall20, r.id))


def _length_lines(m: dict[str, Any]) -> list[str]:
    lines: list[str] = []
    if cc := m.get("chunk_chars"):
        lines.append(f"- Chunk characters: p10 {cc['p10']} · p50 {cc['p50']} · p90 {cc['p90']} · max {cc['max']}")
    for model, r in (m.get("rerank") or {}).items():
        lines.append(
            f"- Rerank `{model}`: max_tokens {r['max_tokens']} · pairs per find p50 {r['pairs_p50']} (max {r['pairs_max']})"
            f" · passage characters p10 {r['passage_chars']['p10']} / p50 {r['passage_chars']['p50']} / p90 {r['passage_chars']['p90']}"
        )
    if load := m.get("load_1m"):
        lines.append(f"- Load average (1 min) at start {load['start']}, at end {load['end']}")
    return lines


_TABLE_HEAD = ("| slice | n | nDCG@10 | Recall@20 | MRR | p50 ms | p95 ms |", "|---|---:|---:|---:|---:|---:|---:|")


def _summary_row(name: str, s: Summary) -> str:
    return f"| {name} | {s.n} | {s.ndcg10:.3f} | {s.recall20:.3f} | {s.mrr:.3f} | {s.p50_ms:.1f} | {s.p95_ms:.1f} |"


def _query_block(r: QueryResult, titles: dict[str, str]) -> list[str]:
    lines = [
        f"### {r.id} · {r.category} · `{r.text}`",
        "",
        f"nDCG@10 {r.ndcg10:.3f} · Recall@20 {r.recall20:.3f} · MRR {r.mrr:.3f} · {len(r.rows)} rows",
        "",
    ]
    if r.rows:
        top = "; ".join(f"`{row.ref}` {_short(titles.get(row.ref, ''))} [{row.match}, g{row.grade}]" for row in r.rows[:5])
        lines.append(f"Returned (top 5): {top}")
    else:
        lines.append("Returned: nothing.")
    if r.missing:
        lines += ["", "Missed answers: " + "; ".join(f"`{ref}` {_short(titles.get(ref, ''))}" for ref in r.missing)]
    lines.append("")
    return lines


def _short(title: str, width: int = 48) -> str:
    return title if len(title) <= width else title[: width - 1] + "…"


def _git_sha() -> str:
    try:
        out = subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True, check=True, cwd=Path(__file__).parent)
    except (OSError, subprocess.CalledProcessError):
        return "unknown"
    return out.stdout.strip()


def evaluate(
    queries: Sequence[Query] | None = None,
    *,
    warm: bool = True,
    base: Path | None = None,
    phrasings: bool = False,
    length: str = "short",
) -> tuple[Report, Corpus]:
    """Build the vault (the ``length`` corpus), run `queries` (all by default), and return the report."""
    queries = list(queries) if queries is not None else load_queries()
    with _workdir(base) as work:
        load_start = os.getloadavg()
        started = time.perf_counter()
        ev = open_eval_vault(work, warm=warm, length=length)
        setup = time.perf_counter() - started
        try:
            results = run_queries(ev, queries, phrasings=phrasings)
        finally:
            ev.components.close()
        runtime = time.perf_counter() - started
        load_end = os.getloadavg()
    corpus = ev.corpus
    by_category = _by_category(results)
    by_lang = {lang: summarize([r for r in results if r.lang == lang]) for lang in ("en", "ru") if any(r.lang == lang for r in results)}
    by_category_en = _by_category([r for r in results if r.lang == "en"])
    meta = {
        "warm": warm,
        "corpus": length,
        "phrasings": phrasings,
        "git_sha": _git_sha(),
        "model": embed.MODEL_NAME,
        "settings": asdict(fuzzy.SETTINGS),
        "entities": len(corpus.entities),
        "anchors": len(corpus.anchors),
        "filler": len(corpus.filler),
        "chunks": ev.chunks,
        "chunk_chars": _spread(ev.chunk_chars),
        "rerank": _rerank_meta(results),
        "load_1m": {"start": round(load_start[0], 2), "end": round(load_end[0], 2)},
        "setup_s": round(setup, 2),
        # macOS reports bytes, Linux kilobytes.
        "peak_rss_mb": round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / (1 << 20 if sys.platform == "darwin" else 1 << 10)),
        "runtime_s": round(runtime, 2),
    }
    return Report(meta, summarize(results), by_category, results, by_lang, by_category_en), corpus


def _spread(values: Sequence[int]) -> dict[str, int]:
    """p10, p50, p90 and max of ``values``."""
    return {
        "p10": int(percentile(values, 10)),
        "p50": int(percentile(values, 50)),
        "p90": int(percentile(values, 90)),
        "max": max(values, default=0),
    }


def _rerank_meta(results: Sequence[QueryResult]) -> dict[str, Any]:
    """What `find` handed the rerank models: the models' max_tokens, and per model the pairs per find and the passage size."""
    out: dict[str, Any] = {}
    for model, spec in rerank.MODELS.items():
        calls = [lens for r in results for m, lens in r.rerank_calls if m == model]
        if calls:
            out[model] = {
                "max_tokens": spec.max_tokens,
                "finds": len(calls),
                "pairs_p50": int(percentile([len(c) for c in calls], 50)),
                "pairs_max": max(len(c) for c in calls),
                "passage_chars": _spread([n for c in calls for n in c]),
            }
    return out


def _by_category(results: Sequence[QueryResult]) -> dict[str, Summary]:
    return {c: summarize([r for r in results if r.category == c]) for c in CATEGORIES if any(r.category == c for r in results)}


@contextmanager
def _workdir(base: Path | None) -> Generator[Path]:
    """`base` as given, or a temporary directory removed afterwards."""
    if base is not None:
        yield base
        return
    with tempfile.TemporaryDirectory(prefix="a2kay-retrieval-eval-") as tmp:
        yield Path(tmp)


def against_baseline(report: Report, baseline: Path | None = None) -> str | None:
    """This run's overall scores beside the recorded baseline's, with the delta.

    ``None`` when the two are not the same experiment: a cold run against a warm baseline, or a
    subset of the queries (``--only``, ``--lang``) against the full set.
    """
    baseline = baseline or BASELINES[report.meta.get("corpus", "short")]
    if not baseline.is_file():
        return None
    recorded = json.loads(baseline.read_text(encoding="utf-8"))
    then = recorded["overall"]
    if recorded["meta"]["warm"] != report.meta["warm"] or then["n"] != report.overall.n:
        return None
    now = asdict(report.overall)
    names = {"ndcg10": "nDCG@10", "recall20": "Recall@20", "mrr": "MRR"}
    parts = [f"{label} {then[key]:.3f} -> {now[key]:.3f} ({now[key] - then[key]:+.3f})" for key, label in names.items()]
    return f"vs baseline ({recorded['meta']['git_sha']}): " + " · ".join(parts)


def write_report(report: Report, corpus: Corpus, out_dir: Path) -> tuple[Path, Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    json_path, md_path = out_dir / "report.json", out_dir / "report.md"
    json_path.write_text(report.to_json(), encoding="utf-8")
    md_path.write_text(report.to_markdown(corpus), encoding="utf-8")
    return json_path, md_path


__all__ = [
    "BASELINE",
    "BASELINES",
    "CATEGORIES",
    "EvalVault",
    "Query",
    "Report",
    "against_baseline",
    "evaluate",
    "load_queries",
    "ndcg_at",
    "open_eval_vault",
    "recall_at",
    "reciprocal_rank",
    "run_queries",
    "write_report",
]
