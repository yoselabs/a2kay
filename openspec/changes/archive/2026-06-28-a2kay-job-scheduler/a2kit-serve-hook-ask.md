# a2kit ask: serve-scoped on-serve background services + `ServeContext`

**Repo to implement in:** a2kit (`/Users/example-user/Workspaces/a2kit`)
**Consumer:** a2kay change `a2kay-job-scheduler` (gated on this landing)
**Date raised:** 2026-06-19
**Pattern precedent:** ADR-0029 (a2kit internal spoke), shipped 0.44 — same co-evolution: a2kay needs a serve primitive, a2kit grows the minimal hook, a2kay consumes it.

---

## One-line summary

Let an a2kit `App` register **on-serve services** (background coroutines) that
`serve` runs as concurrent tasks inside its shared `async with runtime:` block,
each handed a `ServeContext` carrying the bound `--internal-uds` path. Invoked
**only** by `serve` (never by plain CLI verbs).

---

## Why (context)

a2kay is adding an in-`serve` job scheduler. It must:
- start a long-running background task **when `serve` starts** (eager), that lives
  for the whole serve lifetime and shares the one runtime / `SINGLETON` store;
- run **only** under `serve` — never for a one-shot CLI verb like
  `a2kay entity read` (firing jobs during a CLI invocation would be a serious bug);
- learn the bound `--internal-uds` socket path so it can dial the internal spoke
  (it drives jobs as loopback subprocesses over that socket).

a2kit 0.44 exposes **no mechanism** that satisfies all three. The two concrete
gaps (verified by reading the installed/source a2kit):

1. **No serve-scoped, eager lifecycle hook.** `App(lifespan=)` and
   `Router.lifespan` were removed in 0.43. The only remaining hook,
   `Router.__aenter__`/`__aexit__`, is **lazy and dispatch-scoped** — it fires on
   the first dispatch of one of that router's tools
   (`runtime.py` `_ensure_router_entered`). A plain CLI verb *is* a dispatch, so a
   scheduler hung off a router would run in CLI mode; and in serve mode it would
   not start until some tool was called. Wrong primitive.
2. **The bound `internal_uds` is not exposed to app code.** It is threaded
   CLI → `serve_cmd` → `serve_process(internal_uds=...)` → `_serve_with_spoke(uds_path=...)`
   and stored on no runtime/config/env object app code can read.

---

## Inputs (a2kit state today — what exists to build on)

- **CLI flag** — `packages/cli/_serve.py:63-75`: `--internal-uds PATH` typer option,
  passed into `serve_cmd` → `serve_process(runtime, transport=..., host=..., port=...,
  internal_uds=internal_uds, mcp_options=...)` (`_serve.py:103-110`).
- **`serve_process`** — `packages/serve.py:161`: the single serve entry point.
  `internal_uds is None` → single-listener paths (stdio MCP, or http multiplex via
  `build_parent_app`). `internal_uds` set → `asyncio.run(_serve_with_spoke(...))`.
- **`_serve_with_spoke`** — `packages/serve.py:212`: builds the spoke app
  (`build_http_app(runtime, auth_target="internal")`, line 235), makes the `0600`
  UDS socket (`_make_uds_socket`, line 236), then under **one**
  `async with runtime:` (line 239) runs the spoke + public listeners under one
  `asyncio.gather(*coros)` (line 251), with `_cleanup_uds` in `finally`.
- **`App` composition** — subclass-based, ClassVars `routers=(...)`,
  `providers=(...)` (a2kay uses this in `app.py::app_from_components`). A new
  registration axis fits this existing shape.
- **What a2kay will provide as the input to the hook:** one coroutine factory —
  `async def scheduler_service(ctx: ServeContext) -> None` — closing over a2kay's
  `LeaseRegistry` / `VaultLayout` / run-history store.

---

## Outputs (what to add to a2kit)

### 1. A `ServeContext` value object

```python
@dataclass(frozen=True)
class ServeContext:
    internal_uds: str | None   # the bound --internal-uds path, or None when no spoke
    transport: str             # "stdio" | "http"
```

(Place wherever a2kit keeps serve public types; export it, e.g. `a2kit.ServeContext`
or `from a2kit.packages.serve import ServeContext`.)

### 2. An `App` registration axis for on-serve services

A service is `async def (ctx: ServeContext) -> None`. The App declares them in the
same ClassVar style as `routers=`/`providers=`:

```python
class MyApp(a2kit.App):
    serve_services = (my_service,)   # tuple of service coroutine-functions
```

(Whatever the canonical name — `serve_services` preferred for symmetry with
existing axes. If a method-based registration is more idiomatic, that's fine too;
the requirement is *a stable way for the App to hand serve a list of services*.)

### 3. `serve_process` runs the services inside the serve lifecycle

- **stdio / http single-listener paths** *and* **the spoke path** must all run any
  registered services concurrently with the listener(s), under the same
  `async with runtime:` they already use (the spoke path) or one that should now
  wrap them (the single-listener paths, so services get the entered runtime too).
- Each service is launched as `service(ServeContext(internal_uds=<bound path or None>,
  transport=<transport>))` and added to the `asyncio.gather` (or an equivalent
  task set), so a service crash surfaces like a listener crash.
- On shutdown (`should_exit` / cancellation), services are **cancelled** and
  awaited (best-effort), before/with `_cleanup_uds`.

### 4. CLI verbs never run services

`app.cli` dispatch of ordinary verbs (`run()` → `cli.main(...)`) must **not** invoke
any service. Only `serve` does. (This falls out naturally if services are launched
solely inside `serve_process`.)

---

## Behavior requirements (acceptance criteria)

- **Serve-scoped:** running any CLI verb (e.g. `--help`, `entity read`) starts **zero**
  services. Only `serve` starts them.
- **Eager:** services start when `serve` starts, not on first tool dispatch.
- **Path exposure:** under `serve --internal-uds PATH`, a service receives
  `ctx.internal_uds == PATH`. Under `serve` without the flag,
  `ctx.internal_uds is None`.
- **Shared runtime:** services run under the same entered `runtime` / `SINGLETON`
  container as the listeners (so they can use the same store handles / DI).
- **Lifecycle-safe:** services are cancelled and awaited on serve shutdown; a
  service raising should not silently hang serve.
- **No-op default:** an App with no `serve_services` behaves exactly as today.

---

## Justification (why this shape, alternatives rejected)

- **Why an a2kit hook (not solved in a2kay):**
  - *Router `__aenter__` (a2kay-only)* — rejected: dispatch-scoped + lazy, so it
    fires in CLI mode and not at serve start. Fundamentally the wrong trigger.
  - *a2kay owns its own `serve` command wrapping `serve_process`* — rejected: it
    reimplements serve dispatch and couples a2kay to a2kit's private
    `_serve_with_spoke`/gather topology. Since the same person owns a2kit, putting
    the hook *in* a2kit is strictly cleaner and reusable by any a2kit app.
- **Why `ServeContext` instead of just exposing the path on the runtime** — keeps
  serve-only concerns out of the always-on runtime/config surface; a value object
  is explicit, immutable, and extensible (future serve knobs).
- **Why ClassVar `serve_services` (mirrors `routers=`/`providers=`)** — consistent
  with a2kit's subclass-App authoring model; no new registration paradigm.
- **Why run inside the existing `async with runtime:` / gather** — services must
  share the one DI root + store handle the listeners use, and inherit the same
  shutdown path; the gather already gives crash/cancel semantics for free.
- **Loose coupling:** a2kit gains a generic "background service during serve"
  primitive (useful beyond a2kay — health beacons, cache warmers, metrics
  pushers). a2kay registers exactly one service and stays ignorant of serve's
  internals.

---

## How a2kay will consume it (downstream contract)

- Bump a2kay's `pyproject` a2kit pin to the release containing this hook.
- `app.py::app_from_components(c)` registers one service on the App's
  `serve_services`:
  ```python
  class _Kay(a2kit.App):
      routers = (...)
      providers = (...)
      serve_services = (make_scheduler_service(c),)   # closes over c.leases / c.layout / history store
  ```
- The scheduler service returns immediately if `ctx.internal_uds is None`
  (no spoke → nothing to drive); otherwise it polls jobs and dispatches due ones
  through `JobSpawner.run(name, spoke_uds=ctx.internal_uds)` off the event loop.
- See `a2kay-job-scheduler` design D1/D2 for the full consumer design.

---

## Out of scope for this a2kit ask

- The scheduler itself, job metadata, run history — all a2kay-side.
- Cron expressions, misfire handling — a2kay-side, deferred.
- Any change to the public MCP/API edge auth or the spoke's `TokenAuth`.
- Service ordering guarantees / inter-service dependencies — v1 launches them
  unordered and independent; add ordering only if a real need appears.

---

## Definition of done (a2kit side)

- `ServeContext` + `serve_services` (or equivalent) shipped and exported.
- `serve_process` launches services for stdio, http, and spoke paths, cancels them
  on shutdown.
- Tests: CLI verb → no service; `serve --internal-uds` → service runs with
  `ctx.internal_uds` set; `serve` no flag → service runs with `None`; shutdown
  cancels services.
- a2kit released; a2kay pin bumped.
