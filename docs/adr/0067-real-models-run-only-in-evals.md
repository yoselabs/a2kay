---
id: 0067
title: Real models run only in evals — never in the gate or CI
statement: just check and CI never load real weights; a test that needs one becomes an eval in src/evals/, run by just eval and explicit local runs against recorded baselines.
concerns: [tests]
status: accepted
decided_by: owner
updated: 2026-11-09
---

# 0067 — Real models run only in evals

## Decision

1. **The gate never loads real weights.** `just check`, `just test`, plain `pytest` and CI run
   with fake models only (`A2KAY_FAKE_MODELS`). A test that only *depends* on a model —
   an integration or use-case test that searches — fakes it: what it checks is a2kay's
   behaviour, not what the model ranks.
2. **What needs a real model is an eval, not a test.** Model checks (the former `model` layer, now `src/evals/models/`, `just eval models`),
   the retrieval eval (`src/evals/retrieval/`, `just eval retrieval`; formerly `tests/retrieval_eval/`) and model comparisons
   such as a reranker swap live in `src/evals/`: a sub-project of this repository, one folder per
   eval, run by `just eval <name>` (and `just eval` for all), never collected by the gate's
   pytest (`testpaths = ["tests"]`).
3. **Evals run explicitly outside the gate.** Use local `just eval` commands and retain their
   reports. ADR 0079 retires the hosted pipeline and schedule. An eval never gates a push or a
   deploy, and running a real model needs its own authorization.
4. **A result that matters is recorded.** An eval's baseline is a file in `src/evals/<name>/`,
   re-recorded deliberately with the change that moves it.

## Why

- Real weights cost minutes and gigabytes, differ by machine (Metal, CPU) and are not what a
  code change usually breaks; they made the gate slower and machine-dependent (SKIPPED in CI,
  run on the Mac), so "green" meant different things in different places.
- What a model ranks is a quality question with a number, not a pass/fail: it wants a report and
  a baseline, which a test layer cannot give.

## Rejected

- **Keep `test-model` in `just check` where the cache exists** (the 2026-10-11 decision): the gate
  then differs by machine, and a dev box with the cache pays minutes per check.
- **A separate repository for evals**: they import a2kay's internals and must move with them.

## Consequences

- Supersedes the 2026-10-11 rule that `just check` runs `test-model` where the cache exists
  (AGENTS.md §1, `pyproject.toml` markers).
- The `model` marker and `just test-model` are gone: each `model` test either moved to
  `src/evals/models/` (it checked what the model embeds, or the real pull) or runs on the fake in the
  gate (it needed a model only on the way).

## History

- 2026-10-21: proposed (owner: "if we want to run pipelines with real models, that should be a
  separate pipeline; isolate every test that needs a real model; evaluations get their own
  sub-project and pipelines"). The layout (`src/evals/`, `just eval`, `evals.yml`) is the
  orchestrator's proposal, for the owner to confirm.
- 2026-10-21: the `model` layer became the `models` eval (a2kay-3zs1.3); the marker is gone.
- 2026-10-21: accepted by the owner, with the layout as built: `src/evals/` (retrieval, models, rerank), `just eval`, `evals.yml` (by hand and weekly).
- 2026-11-09: ADR 0079 retires the hosted eval pipeline and schedule; local commands and baselines remain.
