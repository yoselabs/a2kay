# Tasks

## Dependency

- [x] Add `croniter` to `pyproject.toml` dependencies

## Code

- [x] `schedule.py`: add `cron_is_due`, `is_valid_cron`, and the `schedule_is_due` router (interval vs cron vs invalid); keep `parse_interval`/`is_cron_like`/`is_due` exported
- [x] `scheduler.tick`: call `schedule_is_due`; drop the interval-only branch + cron skip-and-log; import updated

## Tests

- [x] `tests/services/jobs/test_schedule.py`: cron never-run-no-backfire, due-after-scheduled-fire, step expression, invalid-never-due, and `schedule_is_due` routing (interval/cron/invalid)

## Verify

- [x] `openspec validate --strict cron-schedules` passes
- [x] `make check` green whole-tree (no carve-outs)
