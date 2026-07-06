# Cron schedules for jobs

## Why

The scheduler supports **interval** schedules only (`"30s"`, `"6h"`, `"1d"`).
Cron expressions (`"0 3 * * *"`, `"*/15 * * * *"`) are recognized and
**skipped-and-logged** (`schedule.py` / `scheduler.tick`) — a job that declares a
cron schedule never fires. Intervals cannot express "at 03:00 daily" or "Mondays
at 09:00", which is exactly what maintenance jobs (a nightly profile digest, a
weekly reconcile) want. This lifts cron from recognized-but-unsupported to
first-class.

## What Changes

- Add the `croniter` dependency (robust cron parsing + next-fire computation;
  hand-rolling cron is a correctness liability — ranges, steps, DST).
- `schedule.py`: add `cron_is_due(spec, last_run_at, now)` and a single
  `schedule_is_due(spec, last_run_at, now)` entry point that routes interval vs
  cron vs invalid. Cron due-ness = `croniter(spec, last_run or now).get_next() <=
  now`, so a **never-run** cron job fires at its *next* scheduled time (no
  backfire for every past occurrence on discovery); once it has run, it is due
  when a scheduled fire has passed since the last run.
- `scheduler.tick`: call `schedule_is_due` instead of the interval-only check +
  cron skip-and-log. Everything else (off-loop dispatch, overlap suppression,
  trust gate) is unchanged — cron only changes *when* a job is due.

## Non-goals

- Timezone-per-job — cron is evaluated in the scheduler's clock (UTC, as the
  history timestamps already are). A per-job tz field can come later if wanted.
- Seconds-granularity cron (6-field). Standard 5-field only; sub-minute cadence is
  what intervals are for.
