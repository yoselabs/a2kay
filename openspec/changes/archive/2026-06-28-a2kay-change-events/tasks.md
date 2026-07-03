## 1. ChangeEvent + ChangeEventBus (tests first)

- [x] 1.1 Write `tests/core/test_events.py`: `ChangeEventBus.subscribe(cb)` returns an unsubscribe callable; `publish(event)` invokes every current subscriber synchronously; publishing with no subscribers is a no-op; a detached subscriber stops receiving; the bus holds no state beyond its subscriber set. `ChangeEvent` is a frozen dataclass with `kind/id/uri/op/instance/at` and optional `old_uri`.
- [x] 1.2 Add `src/a2kay/core/events.py`: `ChangeEvent` (frozen, `op: Literal["created","updated","deleted","moved"]`, `old_uri: str | None = None`) + `ChangeEventBus` (`subscribe -> unsubscribe`, `publish`). Pure in-memory, synchronous, no persistence.

## 2. Trigger matching (tests first)

- [x] 2.1 Write `tests/services/jobs/test_triggers.py`: `trigger_matches("project.created", event)` true/false cases; `*.updated`, `project.*`, `*.*`, bare `*` (sugar for `*.*`); a non-two-segment trigger never matches; `jobs_for_event(records, event)` returns the names of valid jobs with at least one matching trigger (and skips invalid / no-trigger jobs).
- [x] 2.2 Add `src/a2kay/services/jobs/triggers.py`: `trigger_matches(trigger, event)` (split on `.`, segment-wise literal-or-`*`) + `jobs_for_event(records, event)` (filter discovered `JobRecord`s). Stdlib only.

## 3. Emit ChangeEvents from the entity write path (tests first)

- [x] 3.1 Update/extend `tests/routers/test_entity_*.py` (or a new `tests/routers/test_entity_events.py`): with a `ChangeEventBus` injected and a recording subscriber attached, `create` publishes `op="created"` (correct kind/id/uri) after commit; `update` → `updated`; `delete` → `deleted`; `move` → `moved` with `old_uri` set; a rejected write (validation error / version mismatch) publishes nothing; with no bus injected the verbs behave exactly as today.
- [x] 3.2 Add an optional `events: ChangeEventBus | None = None` to `EntityRouter.__init__` (stored as `self._events`, mirroring `search`/`write_guard`). Publish at the post-commit seam (after `self._search_update(...)`, before `return`) in create/update/delete/move, guarded by `if self._events is not None`. op mapping per design D2; `move` sets `old_uri`. Use `self._uri(kind, id)` for the uri. No emission from `convert`/`upload` in v0.1 (deferred).

## 4. Fold the event source into the in-serve job service (tests first)

- [x] 4.1 Extend `tests/services/jobs/test_scheduler.py` (or add `test_event_dispatch.py`): drive `JobScheduler.on_change(event)` directly with a fake clock + stub spawner + a real `RunHistoryStore`. Assert (a) an event matching a job's trigger dispatches it once, off the loop, recorded; (b) a non-matching event dispatches nothing; (c) a job already in the in-flight set is not double-fired by an event (shared overlap set with the time path); (d) `on_change` returns promptly (schedules the handler, does not block the caller). Keep the existing time-trigger tests green (behavior unchanged).
- [x] 4.2 Refactor `src/a2kay/services/jobs/scheduler.py`: extract the "dispatch if not already in flight" step into `_schedule(name)` (used by `tick`); add `on_change(event)` (sync subscriber: capture the running loop, `loop.create_task(self._handle_change(event))`, return) and `async def _handle_change(event)` (`discover` + `jobs_for_event` + `_schedule` each match). Shared `_in_flight`/`_history`/`_spawner` — no second handle.

## 5. serve wiring — one service drives both trigger sources (tests first)

- [x] 5.1 Update `tests/test_app.py`: `app_from_components(c)` still registers exactly one on-serve service; building components constructs a `ChangeEventBus` (`c.events`) and the `EntityRouter` receives it (assert the router publishes to the same bus instance). The service remains inert with a no-spoke `ServeContext` stand-in.
- [x] 5.2 In `app.py`: `build_components` constructs `events = ChangeEventBus()`, adds it to `Components`, and injects it into `EntityRouter(events=events)`. Rename `make_scheduler_service` → `make_job_trigger_service(components)`: inert if `ctx.internal_uds is None`; else open the one `RunHistoryStore`, build `JobSpawner` + `JobScheduler`, **subscribe `scheduler.on_change` to `components.events`**, run the time loop for serve's lifetime; on shutdown unsubscribe + drain + close. Register it on `_Kay.serve_services`.

## 6. e2e proof (write → bus → dispatcher → spoke → core)

- [x] 6.1 Write `tests/test_change_events_e2e.py` (mirror `test_scheduler_e2e`): build components + app, stand up the spoke over a tmp `0600` UDS with the runtime held, trust the vault, drop an inline job with `triggers: ["project.created"]` (no `schedule`) that writes a marker entity via `ctx`, subscribe the dispatcher (drive `make_job_trigger_service`'s wiring or `scheduler.on_change`) with a `ServeContext(internal_uds=uds)`, then perform a `create` of a `project` through `components.entity_router` while the spoke serves. Assert: the write published an event, the matching job fired through the spawner, its `ctx` write landed in the core (parent read), a history row was recorded, the lease was revoked, and the subprocess opened no store of its own.
- [x] 6.2 The triggered job is written inline in the e2e (its fixture, not a shipped sample) — avoids an RG001 near-duplicate of `loopback_proof.py`.

## 7. Verification

- [x] 7.1 Whole-codebase `make check` green (ruff + ty + a2lint + pytest), per AGENTS.md §1 — no carve-outs.
- [x] 7.2 `openspec validate a2kay-change-events --strict` clean.
