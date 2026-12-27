"""`python -m evals.retrieval` — run the retrieval eval and write its report.

`just eval retrieval` runs this warm (every chunk embedded, as a served index is once
search-warm has drained). `--cold` skips the embedding model: keyword ranking only. The run
ends with its overall scores against `baseline.json`, the recorded run.
"""

from __future__ import annotations

import argparse
from dataclasses import replace
from pathlib import Path

from evals.retrieval import LENGTHS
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
    parser.add_argument("--set", nargs="*", default=[], metavar="KNOB=VALUE", help="related-tier knobs (search Settings) for this run")
    parser.add_argument("--embedder", default=None, help="an embedding candidate (embed.CANDIDATES) for this run")
    parser.add_argument(
        "--corpus", choices=LENGTHS, default="short", help="short: the recorded baseline's bodies; long: real-note-length bodies"
    )
    parser.add_argument(
        "--tokens", nargs="*", default=[], metavar="MODEL=N", help="a rerank model's max_tokens for this run (rerank.MODELS)"
    )
    parser.add_argument("--base", type=Path, default=None, help="keep the vault, index and embeddings here, and reuse them next run")
    parser.add_argument("--floor", action="store_true", help="score true vs noise related rows and print the related floor to set")
    args = parser.parse_args(argv)
    _apply(args.set)
    _apply_tokens(args.tokens)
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
    if args.floor:
        from evals.retrieval.floor import run  # noqa: PLC0415 — only this mode

        return run(queries, args.out_dir, length=args.corpus, base=args.base)
    report, corpus = evaluate(queries, warm=not args.cold, phrasings=args.phrasings is not None, length=args.corpus, base=args.base)
    json_path, md_path = write_report(report, corpus, args.out_dir)
    s = report.overall
    scores = f"nDCG@10 {s.ndcg10:.3f} · Recall@20 {s.recall20:.3f} · MRR {s.mrr:.3f}"
    print(
        f"{s.n} queries ({report.meta['corpus']} corpus, {'warm' if report.meta['warm'] else 'cold'}) · {scores}"
        f" · p50 {s.p50_ms:.1f} ms · p95 {s.p95_ms:.1f} ms"
    )
    for lang, ls in report.by_lang.items():
        print(f"  {lang}: n={ls.n} nDCG@10 {ls.ndcg10:.3f} · Recall@20 {ls.recall20:.3f} · MRR {ls.mrr:.3f}")
    delta = against_baseline(report)
    print(delta or "vs baseline: not comparable (a cold run or a subset of the queries)")
    print(f"report: {md_path}  {json_path}")
    return 0


def _apply_tokens(pairs: list[str]) -> None:
    """Set a rerank model's ``max_tokens`` from ``model=N`` pairs."""
    from a2kay.services.search import rerank  # noqa: PLC0415 — after argument parsing

    for pair in pairs:
        name, _, raw = pair.partition("=")
        rerank.MODELS[name] = replace(rerank.MODELS[name], max_tokens=int(raw))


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
