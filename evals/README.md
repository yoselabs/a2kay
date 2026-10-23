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

## The pipeline: evals.yml

[`.github/workflows/evals.yml`](../.github/workflows/evals.yml) runs the evals on GitHub, on an
`ubuntu-latest` runner (CPU only). It is never a required check and never deploys.

- **Dispatch it** from the Actions tab, or `gh workflow run evals.yml --ref <branch>` (every
  eval) or `gh workflow run evals.yml --ref <branch> -f evals="retrieval"` (some, by folder name,
  space-separated). It also runs every Monday on `main`. `gh run watch` follows it.
- **The result.** The run's summary page has one section per eval: passed or failed, its time, and
  its lines against the baseline (`vs baseline ...`). Every eval runs even when one before it
  fails; the job fails at the end if any did. The reports (`.eval/<name>/report.{json,md}`) and
  each eval's full output (`.eval/<name>.log`) are the run's `eval-reports` artifact:
  `gh run download <run-id> -n eval-reports`.
- **The weights are cached.** `HF_HOME` is one folder that `actions/cache` restores, then
  `a2kay models pull` fills what it misses and verifies (nothing, on a hit), then the cache is
  saved, before any eval runs. Its key is a hash of the pins themselves: each `PINNED` file's
  repository, commit, name, size and SHA-256 in `src/a2kay/services/search/model_cache.py`. A pin
  change downloads the weights once more; nothing else does (not an edit elsewhere in that file,
  not a dependency bump). A cache saved on a branch serves that branch's later runs; one saved on
  `main` serves every branch. A model an eval loads outside `PINNED` (an `--embedder` candidate)
  is not in the key: it downloads on every run.
- **CPU numbers.** A baseline recorded on a Mac with Metal is not like for like with the runner:
  a latency never is, and a score can move in the last digits. A full run takes 30 to 70 minutes,
  nearly all of it the retrieval eval: on the runner's CPU a query takes 14 to 37 s at p50
  (the first runs, 2026-10-21; runners vary), against well under one on Metal. `uv sync` is
  another 5 minutes: the dependencies are not cached. Compare a runner's result with
  an earlier runner's, and re-record a baseline only on purpose (below).

## The evals

| eval | measures | baseline |
|---|---|---|
| [models](models/) | the pinned pull, and a2kay's embedding model on its real weights: 768-d unit vectors, query and passage prompted apart, English–Russian, the long embedder, a clean exit. Pass or fail per check, with its time | every check passes (no file) |
| [rerank](rerank/) | the reranker without torch: bge-reranker-v2-m3 as GGUF on llama.cpp and as ONNX fp32, int8 and uint8, and two small ONNX models, against today's torch fp32. It records `find`'s reranker calls, scores them in one venv per backend, and replays `find` with each backend's scores. Reports nDCG@10, agreement with torch, and latency and RSS per pair. The steps are in its `__main__`; run bare, it reports the score files present or says SKIPPED | [baseline.md](rerank/baseline.md), [baseline.json](rerank/baseline.json) |
| [filing](filing/) | how well cold agents file fictional call, 1:1 and dictation material into a generated vault. Calls no model itself: a person or an agent runs the prompts, then `just eval-filing measure` counts; `just eval filing` alone says SKIPPED | none (compare runs) |
| [retrieval](retrieval/) | ranking quality of `find(text=...)`: nDCG@10, Recall@20, MRR and latency per query category, over a seeded, fictional, bilingual vault; `--corpus long` gives the same entities real-note-length bodies (below) | [baseline.md](retrieval/baseline.md), [baseline.json](retrieval/baseline.json), [baseline-long.json](retrieval/baseline-long.json) |

### retrieval: the short and the long corpus

`python -m evals.retrieval` runs the `short` corpus, the recorded baseline's: bodies of a few
sentences, chunks of a median 42 tokens. It ranks well but cannot see what a reranker's
`max_tokens` or passage count costs, and its latencies are not a real `find`'s.
`--corpus long` builds the same 378 entities, keys, refs and 108 judged queries with bodies as
long as a real note's (a2kay-6x01.42): each answering text stays whole as one block among seeded
paragraphs, bullet lists and tables of neutral text (`longform.py`, `longform_text.yml`), about
30% Cyrillic, at a random place in the body. Chunks are 600 to 1100 characters, and the report
says their sizes, the reranker's pairs per find and its `max_tokens`, and the load average. Its
latency is the real `fuzzy.rerank` path. Each corpus has its own baseline
(`baseline.json`, `baseline-long.json`); a run is compared with its own. Other flags:
`--tokens MODEL=N` sets a rerank model's `max_tokens`, `--set rerank_first=none passages=2` the
related-tier knobs, `--base DIR` keeps the vault and its embeddings to reuse on the next run.
The long corpus embeds about 2,500 chunks: a warm run builds its index in about 10 minutes (3 to 5 with `--base` kept).

### models: checks, run by pytest

What a model embeds is sometimes a plain yes or no (is the vector unit length, does a query land
near its own passage). Those are the `models` eval's checks: pytest functions in
[`models/checks.py`](models/checks.py), the former `model` test layer. `python -m evals.models`
runs pytest over that one file in its own process, with `A2KAY_FAKE_MODELS` unset, records each
check's outcome and time (setup to teardown), writes `report.json` and `report.md`, and prints
the checks that did not pass. It exits non-zero when any did. `-k EXPR` runs some of them.
The first check pulls whatever the Hugging Face cache misses (the Hub, once); the rest load
from the cache offline. `tests/conftest.py` is not loaded: nothing is faked.

A check belongs here only when it needs the weights. A test that only needed a model on the way
(it searches, and what it asserts is a2kay's behaviour) runs in the gate on the fake.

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
