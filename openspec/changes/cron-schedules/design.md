# Design

## Cron due-ness: the never-run policy is the only subtle bit

`cron_is_due(spec, last_run_at, now)` computes `croniter(spec, base).get_next()`
where `base = last_run_at or now`:

- **Never run** (`base = now`): `get_next()` is the first fire strictly *after*
  now → it is not `<= now`, so the job is not due yet and fires at its next
  scheduled time. This deliberately avoids backfiring a freshly discovered
  `"0 3 * * *"` job for the 03:00 that already passed today.
- **Ran before** (`base = last_run_at`): `get_next()` is the first fire after the
  last run; due once that fire is `<= now` — i.e. a scheduled occurrence has
  elapsed since the last run.

This mirrors the interval contract's shape (never-run is handled explicitly)
while matching cron semantics (fire *at* the scheduled time, not immediately).

An unparseable expression is never due — `cron_is_due` catches croniter's error
and logs at debug rather than raising, so a typo'd schedule quietly never fires
(the same failure mode the old skip-and-log had), and `is_valid_cron` exposes the
check for callers/tests.

## Why a single `schedule_is_due` router

The scheduler previously branched inline (parse interval → else cron-skip-log).
Folding the routing into `schedule_is_due(spec, last_run_at, now)` keeps
`scheduler.tick` to one call and puts all schedule semantics in one module: it
returns `parse_interval`-based due-ness for intervals, `cron_is_due` for
cron-like specs, and `False` for empty/invalid. The old `parse_interval` /
`is_cron_like` / `is_due` stay exported (still unit-tested directly and used by
callers/tests) — this is additive.

## croniter, not hand-rolled

Cron correctness (ranges `1-5`, steps `*/15`, lists `1,15`, month/weekday names,
end-of-month, DST transitions, next-fire search) is exactly the kind of thing a
hand-rolled parser gets subtly wrong. `croniter` is a small, pure-Python,
widely-used library. The dependency buys correctness; the alternative buys bugs.

## Clock

Cron is evaluated against the scheduler's `now` (UTC — the same clock the run
history stamps `last_run_at` with), so `base` and `now` are consistent. No
timezone handling this change; a per-job tz is a future add if a real need shows.
