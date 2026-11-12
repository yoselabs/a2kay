---
id: 0078
title: Model jobs reserve each daily attempt before calling
statement: Each job needs an explicit machine-local UTC-day completion-attempt limit; zero is the default, reservations precede provider calls, and failures and interrupted calls consume attempts.
concerns: [job-runtime, llm-adapter]
status: accepted
decided_by: owner
updated: 2026-11-13
---

# 0078 — Model jobs reserve each daily attempt before calling

The owner approved an explicit daily attempt limit with default zero for future minutes jobs
(a2kay-g0wf.1). Historical job-run frequency does not measure model calls, tokens, or cost.

## Decision

- The operator sets `llm.daily_attempt_limits.<job-name>` to a nonnegative integer in the
  machine's `registry.yml`. Missing means zero; malformed values refuse model work.
- One attempt is one `ctx.llm.complete` invocation. Each explicit retry reserves another attempt.
  A reservation commits before the provider is called. Failure and process interruption retain
  the charge. Provider-internal HTTP retries or harness turns are within that invocation;
  this policy does not claim to count them, tokens, or dollars.
- Standalone and spoke-backed jobs use the same instance-local `runs.sqlite` accounting table.
  An atomic conditional insert prevents competing workers from exceeding a job's limit.
  Full SQLite synchronization precedes provider invocation. Run-history pruning never deletes
  accounting; preserve this database with machine-state backups. A lost database loses accounting.
- The UTC date selects the allowance. Restarting a job or server does not reset it. Different
  jobs have separate limits. No automatic provider fallback or quota increase is introduced.
- `doctor` names actual budget refusals or invalid job limits. Idle, disabled jobs are not failures.
  `intro(view="stats")` reports bounded aggregate counts for jobs with current-day attempts or refusals.
  Status reads neither create accounting files nor probe providers. A refusal is recorded separately
  from charged attempts; a successful reservation clears its previous refusal marker.
- Job failures, including provider setup before a context exists, reuse one durable ask per job/error code.
  The next MCP call names the reason and library hint, including after reconnect; repeats are deduplicated.
  A repeat that changes nothing writes nothing: a rewrite is a change event, and other jobs trigger on
  change events. The ask carries no occurrence count; run history has every failure.
  Supported provider names come from anyllm. Typed diagnostics and tracebacks stay in machine-local run
  history. Acknowledgement changes no configuration, trust, budget or pending work. A successful completion
  resolves only earlier failure asks the run did not raise again.
- `a2kay admin run_job --max-model-calls N` lets that one run by hand make up to N model calls,
  whatever the day's ceiling: for development and one-off runs, without editing the registry.
  Its calls are charged to the same day. It is bounded, never a bare force: a run under
  development is the one most likely to loop. Scheduled and event runs never get it, and a
  server started with the variable set does not pass it on.
- The scheduler does not start a model job its limit refused on the current UTC day, by schedule or by
  event: it could only be refused again. A new UTC day or a raised limit lifts this.
  A cheap successful provider factory check can resolve an earlier setup error without a paid probe.
- The engine and deterministic ingestion remain model-free. This policy does not enable jobs,
  approve a paid run, or grant permission to process the live vault.

## Alternatives

- A provisional two-attempt default: rejected; no historical evidence supports it.
- A dollar ceiling: deferred by the owner in favor of an attempt ceiling. Provider cost totals
  remain unknown; zero is not reported as a measured dollar cost.
- Count completed runs: rejected; misses multiple completions, failed attempts, and process death.

## History

- 2026-11-09: owner selected explicit daily attempt limits, default zero, after reviewing the
  difference between an attempt ceiling and a dollar ceiling. No live processing authorized.
- 2026-11-12: a2kay-ypd8. A refused write-call-minutes ran every minute (775 runs on 2026-11-11), and
  each run's rewritten ask woke match-evidence and project-attachment. Unchanged repeats no longer
  write; a refused job waits for the next UTC day.
- 2026-11-13: a2kay-zog5. The owner asked to run past the ceiling for development; a bounded per-run
  `--max-model-calls` instead of an unbounded force flag.
