"""`python -m evals.retrieval` — run the retrieval eval and write its report.

`just eval retrieval` runs this warm (every chunk embedded, as a served index is once
search-warm has drained). `--cold` skips the embedding model: keyword ranking only. `find` ships without its reranker
(a2kay-6x01.34): `--rerank` runs the eval with it on, so one command measures both ways; the
baseline is a run of one kind, and a run of the other prints "not comparable". The run
ends with its overall scores against `baseline.json`, the recorded run.
"""

from __future__ import annotations

import argparse
from dataclasses import replace
from pathlib import Path

from evals.retrieval.runner import against_baseline, evaluate, load_queries, write_report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m evals.retrieval", description=__doc__)
    parser.add_argument("--out-dir", type=Path, default=Path(".eval/retrieval"), help="where report.json and report.md go")
    parser.add_argument("--cold", action="store_true", help="no embeddings: keyword ranking only")
    parser.add_argument("--only", nargs="*", default=None, help="query ids or categories to run (default: all)")
    parser.add_argument("--lang", choices=("en", "ru"), default=None, help="only queries written in this language")
    parser.add_argument(
        "--phrasings", nargs="*", default=None, metavar="CATEGORY", help="send alt_phrasings beside the query (only these categories)"
    )
    parser.add_argument("--set", nargs="*", default=[], metavar="KNOB=VALUE", help="related-tier knobs (fuzzy.Settings) for this run")
    parser.add_argument(
        "--rerank",
        nargs="?",
        const="default",
        default=None,
        metavar="MODEL",
        help="run with the reranker on (the default model, or MODEL); without it the run has none, as find does by default",
    )
    parser.add_argument("--embedder", default=None, help="an embedding candidate (embed.CANDIDATES) for this run")
    args = parser.parse_args(argv)
    _apply(args.set)
    if args.rerank is not None:
        from a2kay.services.search import fuzzy, rerank  # noqa: PLC0415 — after argument parsing

        fuzzy.SETTINGS.rerank = rerank.DEFAULT if args.rerank == "default" else args.rerank
    if args.embedder:
        from evals.retrieval.embedders import select  # noqa: PLC0415 — after argument parsing

        select(args.embedder)
    queries = load_queries()
    if args.only:
        wanted = set(args.only)
        queries = [q for q in queries if q.id in wanted or q.category in wanted]
    if args.lang:
        queries = [q for q in queries if q.lang == args.lang]
    if args.phrasings:
        queries = [q if q.category in args.phrasings else replace(q, alt_phrasings=()) for q in queries]
    report, corpus = evaluate(queries, warm=not args.cold, phrasings=args.phrasings is not None)
    json_path, md_path = write_report(report, corpus, args.out_dir)
    s = report.overall
    scores = f"nDCG@10 {s.ndcg10:.3f} · Recall@20 {s.recall20:.3f} · MRR {s.mrr:.3f}"
    print(f"{s.n} queries ({'warm' if report.meta['warm'] else 'cold'}) · {scores} · p50 {s.p50_ms:.1f} ms · p95 {s.p95_ms:.1f} ms")
    for lang, ls in report.by_lang.items():
        print(f"  {lang}: n={ls.n} nDCG@10 {ls.ndcg10:.3f} · Recall@20 {ls.recall20:.3f} · MRR {ls.mrr:.3f}")
    delta = against_baseline(report)
    print(delta or "vs baseline: not comparable (a cold run or a subset of the queries)")
    print(f"report: {md_path}  {json_path}")
    return 0


def _apply(knobs: list[str]) -> None:
    """Set ``fuzzy.SETTINGS`` fields from ``name=value`` pairs, typed by each field's default."""
    from a2kay.services.search import fuzzy  # noqa: PLC0415 — after argument parsing

    for knob in knobs:
        name, _, raw = knob.partition("=")
        current = getattr(fuzzy.SETTINGS, name)
        value: object = raw
        if isinstance(current, bool):
            value = raw.lower() in {"1", "true", "yes", "on"}
        elif isinstance(current, int):
            value = int(raw)
        elif isinstance(current, float):
            value = float(raw)
        elif raw.lower() in {"none", ""}:
            value = None
        setattr(fuzzy.SETTINGS, name, value)


if __name__ == "__main__":
    raise SystemExit(main())
