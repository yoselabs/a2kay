# evals

Everything in a2kay that needs real model weights (ADR 0067). `just check` and CI never load a
real model; the evals do, on their own.

## What an eval is

- **It needs real weights.** An embedding model, a reranker, a candidate you are comparing. A
  check that only *depends* on a model is a test with the model faked (`A2KAY_FAKE_MODELS`), and
  it belongs in `tests/`.
- **It reports a number, not a pass.** What a model ranks is a quality question: the eval
  scores it and writes a report.
- **It is compared with a recorded baseline.** The baseline lives beside the eval and the run
  prints its delta from it.
- **It never gates a push or a deploy.** Run it when you change what it measures, and say the
  delta in the change.

Everything an eval holds is fictional, like the rest of the repo (AGENTS.md §2): its corpus, its
queries, its names.

## Running

```bash
uv run just eval              # every eval
uv run just eval retrieval    # one, by folder name
```

Each writes its report to `.eval/<name>/` (git-ignored) and ends with its scores against the
baseline. Run one eval at a time on a quiet machine: the scores are deterministic, the latencies
are not.

## The evals

| eval | measures | baseline |
|---|---|---|
| [retrieval](retrieval/) | ranking quality of `find(text=...)`: nDCG@10, Recall@20, MRR and latency per query category, over a seeded, fictional, bilingual vault | [baseline.md](retrieval/baseline.md), [baseline.json](retrieval/baseline.json) |

## Adding an eval

1. **One folder**, `evals/<name>/`, a package (`__init__.py`). Its data (corpus, questions,
   judgments) sits beside the code.
2. **A `__main__`**: `python -m evals.<name> --out-dir DIR` runs it and writes its report into
   `DIR`. `just eval` finds an eval by that file and passes `--out-dir .eval/<name>`.
3. **A baseline**: the first full run's result, committed in the folder (`baseline.json` for the
   numbers, `baseline.md` for how and where it was run), and the run prints its delta from it.
4. **A gate test of the harness**, when the harness runs without real weights (the retrieval
   runner runs cold, keyword-only): it goes in `tests/evals/`, so a refactor of a2kay cannot
   break the eval unseen. The eval itself is never collected by the gate (`testpaths = ["tests"]`).

The code is linted, formatted and type-checked with the rest (`just lint`, `just typecheck`), and
a2kay never imports it (import-linter).

## Re-recording a baseline

A baseline moves only on purpose, in the change that moves it: a ranking change, a new model, or
a change to the corpus or the judgments.

1. Run the eval in full, warm, on a quiet machine: `uv run just eval <name>`.
2. Copy `.eval/<name>/report.json` over `evals/<name>/baseline.json`.
3. In `baseline.md`, add a dated section with the before and after of the slices that moved and
   why, and replace the full report section with `.eval/<name>/report.md`. Say the machine and
   its load: a latency is only comparable on the same machine class.
