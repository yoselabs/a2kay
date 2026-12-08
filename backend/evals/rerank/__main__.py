"""`python -m evals.rerank` — the reranker comparison of docs/research/2026-10-rerank-without-torch.md.

Three steps, so each backend runs in a venv holding only its own runtime (the point is to
measure a reranker *without* torch in the process):

1. ``capture`` (a2kay's venv): run the retrieval eval's queries through ``find`` and record
   every reranker call — the question and the exact passages ``fuzzy.rerank`` hands the model.
   Writes ``calls.json`` (every call), ``calls-sub.json`` (every Russian query and every third
   other one: what a large model can score in reasonable time on a CPU), and ``capture.json``
   (the page with the reranker off).
2. ``score NAME [--calls calls-sub]`` (the candidate's venv, ``backends.CANDIDATES``): score
   the recorded pairs; writes ``<calls>-scores/NAME.json`` with wall and CPU time per pair and
   peak RSS.
3. ``report FILE...`` (a2kay's venv): replay ``find`` with the reranker answered from each
   score file — the real page, graph boost and all — and report nDCG@10 and MRR against the
   eval's judgments plus agreement with the first file (the reference: ``torch-fp32``):
   top-1 agreement, top-3 / top-10 overlap, mean per-call Spearman of the scores. Every
   metric is over the queries all files scored; a file that scored every call also gets its
   full-set nDCG@10. Bare (``just eval rerank``), it reports every score file in the output
   directory against ``baseline.json``, or says SKIPPED when there are none.

Models load from ``HF_HOME`` offline: point it at a throwaway cache. Every backend runs 4
threads. Venvs (``uv venv`` + ``uv pip install``): torch = ``torch==2.14.1+cpu
transformers==5.19.0`` (PyTorch's CPU index); onnx = ``onnxruntime==1.20.1 tokenizers
huggingface-hub numpy``; gguf = a2kay's own venv (llama-cpp-python 0.3.36 is already there).
The embedding cache of the first vault build is kept in the output directory, so later
builds do not embed the corpus again. The numbers the note reports are ``baseline.json``.
"""

from __future__ import annotations

import argparse
import json
import os
import resource
import statistics
import sys
import time
from pathlib import Path
from typing import TYPE_CHECKING, Literal, NotRequired, Protocol, TypedDict, cast

if TYPE_CHECKING:
    from collections.abc import Generator, Mapping, Sequence

    from evals.retrieval.runner import EvalVault, QueryResult

OUT = Path(".eval/rerank")
BASELINE = Path(__file__).with_name("baseline.json")


class _Call(TypedDict):
    """One recorded reranker call: the question and the passages it was handed."""

    q: str
    passages: list[str]


class _QueryRow(TypedDict):
    """One query's page and scores, as `_rows` records it."""

    text: str
    lang: str
    ranked: list[str]
    ndcg10: float
    mrr: float


class _ScoreMeta(TypedDict):
    """What one backend's score run records about itself."""

    name: str
    load_s: float
    pairs: int
    tokens: int
    ms_per_pair: float
    cpu_ms_per_pair: float
    peak_rss_mb: int
    load_avg_1m: float


class _ScoreFile(TypedDict):
    meta: _ScoreMeta
    calls: list[_Call]
    scores: list[list[float]]


class _Run(TypedDict):
    """One score file replayed through `find`."""

    meta: _ScoreMeta
    by_q: dict[str, list[float]]
    rows: dict[str, _QueryRow]


class _Entry(_ScoreMeta):
    """One candidate's line of the report: quality, agreement with the reference, then its score run's own numbers."""

    ndcg10: float
    ndcg10_en: float
    ndcg10_ru: float
    mrr: float
    top1_agree: float
    top3_overlap: float
    top10_overlap: float
    pair_spearman: float
    ndcg10_all_108: NotRequired[float]


def _copy_db(src: Path, dst: Path) -> None:
    """Copy a SQLite file through SQLite (a WAL file's pages included), both handles closed after."""
    import sqlite3  # noqa: PLC0415
    from contextlib import closing  # noqa: PLC0415

    with closing(sqlite3.connect(src)) as a, closing(sqlite3.connect(dst)) as b:
        a.backup(b)


def _vault(out: Path) -> Generator[EvalVault]:
    """The eval vault, built and embedded; the embedding cache is seeded from and saved to ``out``."""
    import tempfile  # noqa: PLC0415

    from a2kay.app import build_components  # noqa: PLC0415
    from evals.retrieval import build_eval_vault  # noqa: PLC0415
    from evals.retrieval.runner import _INSTANCE, EvalVault  # noqa: PLC0415
    from tests._vault import init_plugin_vault  # noqa: PLC0415

    saved = out / "embed-cache.sqlite"
    with tempfile.TemporaryDirectory(prefix="a2kay-rerank-eval-") as tmp:
        vault, config = Path(tmp) / "vault", Path(tmp) / "config"
        init_plugin_vault(_INSTANCE, vault_root=vault, config_root=config, plugin="numbered")
        corpus = build_eval_vault(vault)
        live = config / "a2kay" / _INSTANCE / "embed-cache.sqlite"
        if saved.is_file():
            live.parent.mkdir(parents=True, exist_ok=True)
            _copy_db(saved, live)
        components = build_components(_INSTANCE, vault_root=vault, config_root=config)
        try:
            stats = components.search.build(vault, components.ontology.schemas)
            components.search.embed_pending()
            out.mkdir(parents=True, exist_ok=True)
            _copy_db(live, saved)
            yield EvalVault(corpus, components, vault, stats.chunks, warm=True)
        finally:
            components.close()


def _rows(results: Sequence[QueryResult]) -> dict[str, _QueryRow]:
    return {
        r.id: {"text": r.text, "lang": r.lang, "ranked": [row.ref for row in r.rows], "ndcg10": r.ndcg10, "mrr": r.mrr} for r in results
    }


def capture(out: Path) -> None:
    from a2kay.services.search import fuzzy, rerank  # noqa: PLC0415
    from evals.retrieval.runner import load_queries, run_queries  # noqa: PLC0415

    calls: list[_Call] = []

    def record(query: str, passages: Sequence[str], model: str = rerank.DEFAULT) -> list[float]:
        del model  # one model is measured: the one each score file names
        calls.append({"q": query, "passages": list(passages)})
        return [0.5] * len(passages)

    queries = load_queries()
    fused: list[QueryResult] = []
    for ev in _vault(out):
        rerank.score = record
        fuzzy.SETTINGS.rerank = None
        fused = run_queries(ev, queries)
        fuzzy.SETTINGS.rerank = rerank.DEFAULT
        run_queries(ev, queries)
    lang = {q.text: q.lang for q in queries}
    sub = [c for i, c in enumerate(calls) if c["q"] in lang and (lang[c["q"]] == "ru" or i % 3 == 1)]
    (out / "calls.json").write_text(json.dumps(calls, ensure_ascii=False), encoding="utf-8")
    (out / "calls-sub.json").write_text(json.dumps(sub, ensure_ascii=False), encoding="utf-8")
    (out / "capture.json").write_text(json.dumps({"fused": _rows(fused)}, ensure_ascii=False), encoding="utf-8")
    sys.stdout.write(f"{len(calls)} calls ({sum(len(c['passages']) for c in calls)} pairs), subset {len(sub)} -> {out}" + "\n")


def score(name: str, calls_name: str, out: Path) -> None:
    from evals.rerank.backends import build  # noqa: PLC0415

    calls: list[_Call] = json.loads((out / f"{calls_name}.json").read_text(encoding="utf-8"))
    t0 = time.perf_counter()
    scorer = build(name)
    load_s = time.perf_counter() - t0
    scorer.score("warm up", ["a short passage"])
    scores: list[list[float]] = []
    ntok = pairs = 0
    w0, c0 = time.perf_counter(), time.process_time()
    for c in calls:
        s, n = scorer.score(c["q"], c["passages"])
        scores.append(s)
        ntok += n
        pairs += len(c["passages"])
    wall, cpu = time.perf_counter() - w0, time.process_time() - c0
    meta: _ScoreMeta = {
        "name": name,
        "load_s": round(load_s, 1),
        "pairs": pairs,
        "tokens": ntok,
        "ms_per_pair": round(wall * 1000 / pairs, 1),
        "cpu_ms_per_pair": round(cpu * 1000 / pairs, 1),
        "peak_rss_mb": round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / (1 << 20 if sys.platform == "darwin" else 1 << 10)),
        "load_avg_1m": round(os.getloadavg()[0], 1),
    }
    sys.stdout.write(json.dumps(meta) + "\n")
    dest = out / f"{calls_name}-scores" / f"{name}.json"
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(json.dumps({"meta": meta, "calls": calls, "scores": scores}, ensure_ascii=False), encoding="utf-8")


def replay(files: list[Path], out: Path) -> dict[str, _Run]:
    """``find`` per query with the reranker answered from each file; an unscored pair reads 0.5."""
    from a2kay.services.search import rerank  # noqa: PLC0415
    from evals.retrieval.runner import load_queries, run_queries  # noqa: PLC0415

    queries = load_queries()
    runs: dict[str, _Run] = {}
    for ev in _vault(out):
        for path in files:
            data: _ScoreFile = json.loads(path.read_text(encoding="utf-8"))
            table = {
                (c["q"], p): s for c, ss in zip(data["calls"], data["scores"], strict=True) for p, s in zip(c["passages"], ss, strict=True)
            }

            rerank.score = _answered_from(table)
            by_q = {c["q"]: s for c, s in zip(data["calls"], data["scores"], strict=True)}
            runs[data["meta"]["name"]] = {"meta": data["meta"], "by_q": by_q, "rows": _rows(run_queries(ev, queries))}
    return runs


class _Score(Protocol):
    """``rerank.score``'s signature."""

    def __call__(self, query: str, passages: Sequence[str], model: str = ...) -> list[float]: ...


def _answered_from(table: dict[tuple[str, str], float]) -> _Score:
    """A stand-in for ``rerank.score`` that reads each pair's score from ``table`` (0.5 if absent)."""

    def score(query: str, passages: Sequence[str], model: str = "") -> list[float]:
        del model
        return [table.get((query, p), 0.5) for p in passages]

    return score


def _spearman(a: list[float], b: list[float]) -> float | None:
    if len(a) < 3:
        return None

    def ranks(xs: list[float]) -> list[float]:
        r = [0.0] * len(xs)
        for k, i in enumerate(sorted(range(len(xs)), key=xs.__getitem__)):
            r[i] = float(k)
        return r

    try:
        return statistics.correlation(ranks(a), ranks(b))
    except statistics.StatisticsError:
        return None


def _mean(rows: Sequence[_QueryRow], key: Literal["ndcg10", "mrr"]) -> float:
    return statistics.fmean(r[key] for r in rows) if rows else float("nan")


def report(files: list[Path], out: Path) -> dict[str, Mapping[str, object]]:
    runs = replay(files, out)
    names = list(runs)
    ref = runs[names[0]]
    # The queries every file scored, plus those that never reach the reranker (identical everywhere).
    reranked = {c["q"] for c in json.loads((out / "calls.json").read_text(encoding="utf-8"))}
    common = set.intersection(*(set(r["by_q"]) for r in runs.values()))
    keep = {qid for qid, row in ref["rows"].items() if row["text"] in common}
    fused: dict[str, _QueryRow] = json.loads((out / "capture.json").read_text(encoding="utf-8"))["fused"]
    table: dict[str, Mapping[str, object]] = {
        "_queries": {"scored_by_all": len(keep), "reach_reranker": len(reranked), "en": sum(fused[q]["lang"] == "en" for q in keep)},
        "fused (no reranker)": {"ndcg10": _mean([fused[q] for q in keep], "ndcg10"), "mrr": _mean([fused[q] for q in keep], "mrr")},
    }
    for name, run in runs.items():
        rows = [run["rows"][q] for q in keep]
        rhos = [r for q in common if (r := _spearman(ref["by_q"][q], run["by_q"][q])) is not None]
        top1 = top3 = top10 = 0.0
        for q in keep:
            m, b = run["rows"][q]["ranked"], ref["rows"][q]["ranked"]
            top1 += bool(m) and bool(b) and m[0] == b[0]
            top3 += len(set(m[:3]) & set(b[:3])) / max(1, min(3, len(b)))
            top10 += len(set(m[:10]) & set(b[:10])) / max(1, min(10, len(b)))
        meta = run["meta"]
        entry: _Entry = {
            "ndcg10": _mean(rows, "ndcg10"),
            "ndcg10_en": _mean([r for r in rows if r["lang"] == "en"], "ndcg10"),
            "ndcg10_ru": _mean([r for r in rows if r["lang"] == "ru"], "ndcg10"),
            "mrr": _mean(rows, "mrr"),
            "top1_agree": top1 / len(keep),
            "top3_overlap": top3 / len(keep),
            "top10_overlap": top10 / len(keep),
            "pair_spearman": statistics.fmean(rhos) if rhos else float("nan"),
            "name": meta["name"],
            "load_s": meta["load_s"],
            "pairs": meta["pairs"],
            "tokens": meta["tokens"],
            "ms_per_pair": meta["ms_per_pair"],
            "cpu_ms_per_pair": meta["cpu_ms_per_pair"],
            "peak_rss_mb": meta["peak_rss_mb"],
            "load_avg_1m": meta["load_avg_1m"],
        }
        if reranked <= set(run["by_q"]):
            entry["ndcg10_all_108"] = _mean(list(run["rows"].values()), "ndcg10")
        table[name] = entry
    return table


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m evals.rerank", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--out-dir", type=Path, default=OUT)
    sub = parser.add_subparsers(dest="cmd")
    sub.add_parser("capture")
    s = sub.add_parser("score")
    s.add_argument("name")
    s.add_argument("--calls", default="calls", help="calls (every call) or calls-sub (the subset)")
    r = sub.add_parser("report")
    r.add_argument("files", nargs="+", type=Path, help="score files; the first is the reference (torch-fp32)")
    args = parser.parse_args(argv)
    if args.cmd == "capture":
        capture(args.out_dir)
    elif args.cmd == "score":
        score(args.name, args.calls, args.out_dir)
    else:
        files = args.files if args.cmd == "report" else _found(args.out_dir)
        if not files:
            # `just eval` runs every eval bare; this one needs a venv per backend first (steps above).
            sys.stdout.write(
                f"rerank: SKIPPED -- no score files under {args.out_dir}; run capture and score first (python -m evals.rerank -h)\n"
            )
            return 0
        table = report(files, args.out_dir)
        (args.out_dir / "report.json").write_text(json.dumps(table, indent=1), encoding="utf-8")
        sys.stdout.write(_against_baseline(table) + "\n")
    return 0


def _found(out: Path) -> list[Path]:
    """The score files in ``out``, the reference first; none without the reference."""
    files = sorted(out.glob("calls*-scores/*.json"))
    ref = [f for f in files if f.stem == "torch-fp32"]
    return ref + [f for f in files if f.stem != "torch-fp32"] if ref else []


def _against_baseline(table: Mapping[str, Mapping[str, object]]) -> str:
    """nDCG@10 and same-first-result per candidate, beside the recorded run's."""
    base = json.loads(BASELINE.read_text(encoding="utf-8"))["quality_on_subset"]
    lines = ["candidate: nDCG@10 (baseline) · same first result as torch (baseline)"]
    for name, row in table.items():
        if name.startswith("_") or "top1_agree" not in row:
            continue
        entry = cast("_Entry", row)  # `top1_agree` marks a candidate's line
        was = base.get(name, {})
        lines.append(
            f"  {name}: {entry['ndcg10']:.3f} ({was.get('ndcg10', float('nan')):.3f}) · "
            f"{entry['top1_agree']:.0%} ({was.get('top1_agree', float('nan')):.0%})"
        )
    return "\n".join(lines)


if __name__ == "__main__":
    raise SystemExit(main())
