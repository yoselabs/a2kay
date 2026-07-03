## Context

`a2kay-job-scheduler` shipped time triggers: an on-serve service polls jobs and
dispatches due ones through the loopback `JobSpawner`, off the event loop,
overlap-suppressed, recorded to a single-writer `RunHistoryStore`. `JobMeta`
already carries `triggers: tuple[str, ...]` (AST-parsed) but nothing consumes it.

This change adds **event** triggers: a `ChangeEvent` emitted after every
committed entity write, an in-process bus, and a dispatcher that fires
`trigger`-matching jobs through the *same* spawner/history/overlap machinery.

Facts from reading the write path (`routers/entity.py`, `core/write_guard.py`,
`core/uri.py`, `app.py`) that drive the design:

1. **The post-commit seam is per-verb.** Each write verb (create/update/delete/
   move) ends with `frontmatter_io.write`/`unlink` → `self._reindex()` →
   `self._search_update(...)` → `return`. The point *after* `_search_update()`
   and before `return` is where file + graph + search are all durable and no
   exception can have been raised. `WriteGuard` is a bare `async with` lock with
   **no** post-commit hook, and `@audited` fires in a `finally` (on failures
   too) — so emission must be **per-verb at that seam**, not centralized.
2. **`EntityRouter` already takes optional injected collaborators**
   (`search=None`, `write_guard=None`); a bus injects identically.
3. **`RunHistoryStore` is single-writer per process and must not be a
   `build_components` store** — the standalone `DirectCtx` job subprocess
   re-runs `build_components`, so any store opened there is reopened in the child
   (the lesson from the scheduler change). The scheduler therefore opens the one
   history handle *inside its serve service*.

Fact (3) is decisive for the dispatcher's shape (Decision D4).

## Goals / Non-Goals

**Goals:**
- Emit a `ChangeEvent` after every committed entity write (create/update/delete/
  move), only on success, carrying enough to match triggers (kind, id, uri, op).
- In `serve` (and only there), fire jobs whose declared `triggers` match a
  `ChangeEvent`, through the loopback spawner, off the loop, recorded, with the
  same overlap suppression as time triggers — and **shared** with them, so a job
  with both a schedule and a trigger is never double-fired.
- Keep CLI verbs and a spoke-less `serve` inert (no dispatcher, no firing).

**Non-Goals:**
- The filesystem watcher daemon (`a2kay-daemon`) — a *second* ChangeEvent source
  for this same bus. This change only emits from a2kay's own write path.
- `convert`/`upload` emission — deferred (v0.1 emits from the four core write
  verbs; convert/upload are rarer and purely additive later). Logged, not silent.
- Cron schedules, per-event queueing (v0.1 *coalesces*: a trigger arriving while
  the job runs is dropped, like the scheduler skips a tick), remote exposure.

## Decisions

### D1 — `ChangeEvent` + `ChangeEventBus` live in `core/events.py`

A neutral home both the producer (`routers/entity.py`) and the consumer
(`services/jobs/...`) already depend on, avoiding a router→jobs import edge.

```python
@dataclass(frozen=True)
class ChangeEvent:
    kind: str
    id: str
    uri: str
    op: Literal["created", "updated", "deleted", "moved"]
    instance: str
    at: datetime
    old_uri: str | None = None   # set for moved (the pre-move uri)

class ChangeEventBus:
    def subscribe(self, cb: Callable[[ChangeEvent], None]) -> Callable[[], None]: ...  # returns unsubscribe
    def publish(self, event: ChangeEvent) -> None: ...   # calls each subscriber synchronously
```

The bus is a plain in-memory synchronous publish/subscribe — no async, no
persistence. `publish` with zero subscribers is a cheap no-op (the CLI / job
subprocess case). Subscribers must be cheap (see D3).

### D2 — Emission seam: per-verb, post-commit, only on success

`build_components` constructs one `ChangeEventBus` and injects it into
`EntityRouter` (`events=...`, optional like `search`). Each of create/update/
delete/move publishes at the seam after `self._search_update(...)`:

```python
self._search_update(changed=[rel])
if self._events is not None:
    self._events.publish(ChangeEvent(kind=kind, id=entity_id, uri=uri,
                                     op="created", instance=self._instance, at=now()))
return CreateResult(...)
```

op mapping: create→`created`, update→`updated`, delete→`deleted`, move→`moved`
(with `old_uri`). A validation/precondition failure raises before the seam, so
**no event is published for a rejected write** — transactional-outbox-trivial
under the single writer (publish strictly after commit).

### D3 — One shared on-serve service drives BOTH trigger sources

**Why folded, not a second service:** the dispatcher must record runs to the
*same* `RunHistoryStore` the scheduler writes. That store is single-writer per
process and cannot be a `build_components` store (fact 3), so it is opened inside
the serve service. Two independent `serve_services` coroutines would each try to
open `runs.duckdb` → a same-process DuckDB lock conflict. Folding into one
service that opens the history handle once — and shares one `JobSpawner` and one
in-flight `set[str]` — is the only design that respects single-writer history and
also prevents double-firing a job that has both a `schedule` and a `trigger`.

`JobScheduler` gains an **event entry point** alongside its time `tick`:
- extract the existing "dispatch if not already in flight" into `_schedule(name)`
  (used by both `tick` and the new handler);
- add `on_change(event)` (sync, the bus subscriber): it captures the running loop
  and does `loop.create_task(self._handle_change(event))` and returns at once, so
  `publish` (called inside the write verb, holding `WriteGuard`) stays cheap and
  the write returns immediately;
- `_handle_change(event)` (async, off the write's critical path): `discover` the
  jobs, and for each valid job whose `triggers` match the event, `_schedule(name)`.

The factory (renamed `make_job_trigger_service(components)`, replacing
`make_scheduler_service`) returns the one serve service: inert if
`ctx.internal_uds is None`; else open the history handle, build `JobSpawner`, build
the `JobScheduler`, **subscribe `scheduler.on_change` to `components.events`**, and
run the time loop for serve's lifetime; on shutdown unsubscribe, drain, close.

*Alternative considered:* a standalone `EventDispatcher` service — rejected on the
single-writer-history constraint above.

### D4 — Trigger grammar: `kind.op` with `*` wildcards

A trigger string is two dot-separated segments, each a literal or `*`:
`project.created`, `*.updated`, `project.*`, `*.*`. A bare `*` is sugar for `*.*`.
Match: `(k == event.kind or k == "*") and (o == event.op or o == "*")`. Ops are
the four `ChangeEvent.op` values. Unparseable triggers (wrong segment count) never
match and are logged (the job still runs via schedule / `admin run_job`). A
`triggers.py` helper `trigger_matches(trigger, event)` + `jobs_for_event(records,
event)` keeps matching unit-testable in isolation. *Alternative:* exact `kind.op`
only — rejected; `*` wildcards are cheap and cover "any write" / "any project
change" cleanly.

### D5 — Reactive chains and coalescing (accepted behavior)

In serve, a loopback job's writes go through the core, so they *also* publish
`ChangeEvent`s and can trigger further jobs (reactive chains — the point). Two
guards bound runaway: (a) overlap suppression stops immediate self-recursion (a
job whose write would re-trigger itself is skipped while in flight); (b) v0.1
*coalesces* — a trigger arriving while the job runs is dropped, not queued. Cross-
job cycles (X triggers Y triggers X) are possible and are the author's
responsibility in v0.1; documented, not policed.

## Risks / Trade-offs

- **[refactors the just-archived scheduler]** → `JobScheduler` gains
  `on_change`/`_schedule` and the factory is renamed; the job-scheduler **spec is
  unchanged** (time-trigger behavior identical) and its tests stay green. The
  blast radius is the scheduler module + the one app.py registration line + its
  test reference.
- **[`discover` runs on the loop per change]** → `_handle_change` calls the sync
  `discover` (glob + AST) on the loop thread, like `tick` already does; fine at
  personal-vault job counts. A later cache can come with `a2kay-daemon`.
- **[reactive cycles]** → bounded by overlap suppression + coalescing; cross-job
  cycles are documented as author responsibility (D5).
- **[convert/upload don't trigger in v0.1]** → a known gap (a `*.updated` trigger
  won't see a convert); logged in the proposal/design, purely additive later.
- **[publish on the write's critical path]** → kept O(1): the subscriber only
  schedules a task; no discover/match/dispatch happens inside the write verb.

## Open Questions

- Should `ChangeEvent` carry the new version / a payload hash for jobs that want
  to diff? v0.1 keeps it minimal (kind/id/uri/op); a job re-reads via `ctx` if it
  needs the body.
- Coalescing vs. a 1-deep "re-run once if a trigger arrived during the run" — v0.1
  coalesces; the bounded re-run can come if a real job needs at-least-once.
