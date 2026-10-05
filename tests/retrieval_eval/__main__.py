"""`python -m tests.retrieval_eval` — run the retrieval eval and write its report.

`make eval-retrieval` runs this warm (every chunk embedded, as a served index is once
search-warm has drained). `--cold` skips the embedding model: keyword ranking only.
"""

from __future__ import annotations

import argparse
from pathlib import Path

from tests.retrieval_eval.runner import evaluate, load_queries, write_report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m tests.retrieval_eval", description=__doc__)
    parser.add_argument("--out-dir", type=Path, default=Path(".eval/retrieval"), help="where report.json and report.md go")
    parser.add_argument("--cold", action="store_true", help="no embeddings: keyword ranking only")
    parser.add_argument("--only", nargs="*", default=None, help="query ids or categories to run (default: all)")
    args = parser.parse_args(argv)
    queries = load_queries()
    if args.only:
        wanted = set(args.only)
        queries = [q for q in queries if q.id in wanted or q.category in wanted]
    report, corpus = evaluate(queries, warm=not args.cold)
    json_path, md_path = write_report(report, corpus, args.out_dir)
    s = report.overall
    scores = f"nDCG@10 {s.ndcg10:.3f} · Recall@20 {s.recall20:.3f} · MRR {s.mrr:.3f}"
    print(f"{s.n} queries ({'warm' if report.meta['warm'] else 'cold'}) · {scores} · p50 {s.p50_ms:.1f} ms · p95 {s.p95_ms:.1f} ms")
    print(f"report: {md_path}  {json_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
