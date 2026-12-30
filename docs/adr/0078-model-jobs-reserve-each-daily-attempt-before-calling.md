---
id: 0078
title: Model jobs reserve each daily attempt before calling
statement: Each job needs an explicit machine-local UTC-day completion-attempt limit; zero is the default, reservations precede provider calls, and failures and interrupted calls consume attempts.
concerns: [job-runtime, llm-adapter]
status: accepted
decided_by: owner
updated: 2026-12-29
---

# 0078 — Model jobs reserve each daily attempt before calling

The owner approved an explicit daily attempt limit with default zero for future minutes jobs
(a2kay-g0wf.1). Historical job-run frequency does not measure model calls, tokens, or cost.

## Decision

- The operator sets `llm.daily_attempt_limits.<job-name>` to a nonnegative integer in the
  machine's `registry.yml`. Missing means zero; malformed values refuse model work.
- Before reserving, `ctx.llm.complete` looks for a kept answer keyed by the SHA-256 of JSON
  `[job, provider, model, prompt]`. A hit returns it without spending a daily attempt or a
  per-run model call, even with a zero or exhausted limit. Answers commit with full SQLite
  synchronization in the same machine-local `runs.sqlite` before the job receives them,
  then the attempt is finished. They stay outside the vault and its git history.
  A job rejects an unusable answer with `ctx.llm.reject(prompt, model=...)`: the rejected row
  stays on disk until a fresh answer replaces it. Write failures never reject an answer.
- One attempt is one provider completion on a kept-answer miss. Each explicit retry of a miss
  reserves another attempt.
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
  Status reads never create accounting files or make paid model calls. A refusal is recorded separately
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
- Scheduled and event-driven failures, timeouts and dispatch exceptions hold that job for one minute,
  doubling per consecutive failure up to one hour. Success resets the count; skips neither count nor
  reset it. The hold is in memory. Trigger inputs remain deduplicated and bounded to 1,000 URIs,
  earlier inputs first, until a later eligible tick runs them together. Daily spending and claim retry
  rules still apply. Hold expiry permits an early run for pending trigger inputs or a network-only
  failure; other failed runs without pending inputs wait for their normal schedule. Both record-merge
  modes use the same failure hold.
- Network-only run failures defer failure asks and warnings for four hours from the first failed run
  of the current network streak. Exception types and causal chains classify DNS, connection and remote
  timeout failures; aggregate failures qualify only when every member qualifies. Successful runs,
  including partial successes, and non-network failures end that streak. The category persists in
  local run history, so separate job processes share the same grace period. Health warns after the
  grace period; a subsequent failed attempt raises the usual safe ask. A full successful non-model
  run clears prior recoverable failure asks through either context, including scheduled `claim: false`
  jobs. Network retries retain trigger inputs and use the same exponential hold, capped at one hour.
- The engine and deterministic ingestion remain model-free. This policy does not enable jobs,
  approve a paid run, or grant permission to process the live vault.
- Before starting or claiming a model job, the scheduler checks its pinned provider (otherwise the registry
  provider), program availability and CLI login through any-agent. Only a definite logged-out probe
  refuses an available adapter; an inconclusive probe allows the attempt. Positive and negative checks
  are cached for three minutes. An incapable server leaves the job to its peers without a failure ask;
  an explicit run by hand still reports the error.
- One live, machine-local warning list checks waiting work: call conversations whose minutes are pending,
  and calls arriving after the latest arrival (`created`) of a call referenced through `derived_from`
  by a task with firmness. Graph evidence replaces git history: cleanup commits and hand-made tasks
  without firmness cannot advance it. Calls with tasks or match asks are done; older arrivals count as
  read with nothing to file because the sweep reads oldest first. This is a completion point, not a per-call receipt:
  a local successful run starting after arrival also clears calls with transcripts if it read at least one
  call, reported no failed or blocked items and has no remainder. This covers analyses producing no task.
  Skipped calls without a transcript still warn, naming that missing input. Arrival is `created`, never the call's date.
  An incapable server ignores local failure streaks and budgets; it warns with `provider_refused` only
  when work has waited at least 24 hours. On a capable server a zero, absent or invalid limit warns after
  two hours; otherwise waiting work warns after 24 hours. A valid, applicable job this server can run warns after three consecutive failed or timed-out runs,
  including successful processes reporting failed or blocked items, regardless of call work. Its start is
  the oldest retained failed or timed-out run in the streak, falling back to the oldest item-failure
  report when no run itself failed; a good run clears it. Network-only failures use the four-hour
  grace period instead of this count. Call overdue and refusal warnings clear
  after completion, even on a peer. Reads are cached for 30 seconds; no warning is written to the vault.
  Warning reads log errors and retain their last known list; sync and jobs refresh independently.
  The scheduler's full-sweep clock uses only unscoped runs, persisted in the local history sidecar; old
  rows count as full and retention preserves the latest full run even amid frequent event runs.
- Sync locks and stopped sync warn immediately with files, the first stopped timestamp, pending change count
  and repair instructions. Intro overview/stats, doctor and the web shell consume the same list; the web
  shell polls every five minutes. MCP appends
  one `Warning:` line per session and new problem (job, cause and waiting-work arrival), asking the agent
  to tell the owner; new work warns even when the session missed the previous work clearing. Sync details enrich
  the existing STOP line. The menu-bar glyph changes for stopped sync. Native notifications are
  delivered once per current problem, including across menu-bar restarts. Server status uses one parentless empty-tree JSON commit per
  server at `refs/a2kay/status/<server-id>`, with the same upstream resolution as job claims.
  `A2KAY_SERVER` overrides status identity; otherwise the first hostname is atomically persisted in
  `<config-root>/a2kay/status-server`, outside the vault and shared across instances. Network hostname
  changes cannot leave ghost refs. Job-claim identity is unchanged.
  Notes contain server name, issues (subject, code, since, fixed reason and fix wording), and
  pending sync count. A background service exchanges them every three minutes, including while locked.
  Format 2 adds a UTC-aware `written_at` heartbeat, including when there are no issues. A changed set
  of (subject, code) or format version writes immediately; otherwise the note refreshes every six hours,
  preserving the issues' since times. Restart compares the remote payload before writing. A successful
  exchange warns for format-2 notes older than 36 hours with `peer:<server>:silent` and
  `<server> has been silent since <time>`. Older formats never imply silence. A fresh note or removed ref
  clears the warning. Failed exchanges retain cached peer issues but suppress silence: a local outage
  cannot accuse a peer. The fix gives `git push <upstream-remote> --delete refs/a2kay/status/<server-id>`
  to retire a server permanently. No branch commit or status history accumulates. Overdue work is never published; provider refusal is published only if local
  history contains a successful run of that job. Stopped sync, budget refusal and repeated failures are
  published as machine-specific issues. Errors log once per outage and retain
  cached peers. Warning reads never access the network; peer issues replace local provider/overdue
  warnings for the same subject and never create a local sync STOP. Local notes never include peers.

## Alternatives

- A provisional two-attempt default: rejected; no historical evidence supports it.
- A dollar ceiling: deferred by the owner in favor of an attempt ceiling. Provider cost totals
  remain unknown; zero is not reported as a measured dollar cost.
- Count completed runs: rejected; misses multiple completions, failed attempts, and process death.

## History

- 2026-12-30: a2kay-gk1x. Separate network outage duration from item-failure counts, retain all
  archive failure causes, retry network failures before the next schedule, and date a warning from
  the first actual failed run rather than an earlier partial success.

- 2026-11-09: owner selected explicit daily attempt limits, default zero, after reviewing the
  difference between an attempt ceiling and a dollar ceiling. No live processing authorized.
- 2026-11-12: a2kay-ypd8. A refused write-call-minutes ran every minute (775 runs on 2026-11-11), and
  each run's rewritten ask woke match-evidence and project-attachment. Unchanged repeats no longer
  write; a refused job waits for the next UTC day.
- 2026-11-13: a2kay-zog5. The owner asked to run past the ceiling for development; a bounded per-run
  `--max-model-calls` instead of an unbounded force flag.
- 2026-12-29: a2kay-j7kh.1. Keep paid answers locally so retrying a failed write does not buy
  the same completion again; unusable answers can be rejected explicitly.
