## Why

`a2kay-job-scheduler` shipped **time**-triggered jobs but explicitly deferred
**event** triggers. `JobMeta.triggers` already exists (AST-parsed) yet nothing
fires a job when the vault changes. A personal KB wants reactive jobs — re-index
on write, regenerate a profile when a note lands, fan out a digest when a project
updates — without polling. The single-writer core makes this trivial and exact:
emit a `ChangeEvent` *after* a write commits, match it against declared triggers,
and reuse the loopback `JobSpawner` the scheduler already drives.

## What Changes

- Add a **`ChangeEvent`** value object (kind, id, uri, op ∈ created/updated/deleted/moved, instance, timestamp) emitted at the **post-commit** point of the entity write path (create/update/delete/move) — only on success, never on a validation failure or a rolled-back write.
- Add a small **in-process event bus** the entity router publishes to; subscribers attach in `serve`. Synchronous, single-writer, transactional-outbox-trivial (publish strictly after commit).
- Add an in-serve **trigger dispatcher**: for each `ChangeEvent`, match the declared `triggers` of every valid job (`kind.op` forms, e.g. `project.created`, with `*` wildcards) and dispatch matches off the event loop via `JobSpawner.run(name, spoke_uds=...)` — recorded to the same `RunHistoryStore`, overlap-suppressed, exactly like the scheduler.
- Wire the dispatcher into `serve` (a2kit ADR-0030 `serve_services`, now shipped) so it is **serve-only** and **inert without an internal spoke**, mirroring the scheduler. The publisher (event emission) is always wired; only the *dispatcher subscriber* is serve-scoped.
- Reuse `JobSpawner`, `RunHistoryStore`, the trust gate, and the loopback ctx — all already built. No new execution substrate.

## Capabilities

### New Capabilities
- `change-events`: the post-commit ChangeEvent seam — a value object, an in-process bus published to after every committed entity write, and the in-serve dispatcher that fires `trigger`-matching jobs through the loopback spawner (serve-only, spoke-gated, recorded, overlap-suppressed).

### Modified Capabilities
- `entity-crud`: the create/update/delete/move verbs SHALL publish a `ChangeEvent` after the write commits (and only then). The verbs' return contracts are unchanged.

## Impact

- **New code:** `ChangeEvent` + bus (location decided in design — `core/` vs `services/jobs/`), the trigger-matching dispatcher service, a sample event-triggered job for the e2e.
- **Modified code:** `routers/entity.py` (publish at the post-commit point of each write verb), `app.py::build_components`/`app_from_components` (construct the bus, inject the publisher into `EntityRouter`, register the dispatcher on `serve_services`).
- **Reused unchanged:** `JobSpawner`, `RunHistoryStore`, `TrustStore`/trust gate, `LeaseRegistry`, the loopback ctx, `JobMeta.triggers`.
- **Out of scope (follow-on):** the filesystem watcher daemon (`a2kay-daemon`) — a *second* ChangeEvent source feeding this same bus; cron schedules; remote exposure / multi-tenant.
- **DoD:** whole-codebase `make check` green (AGENTS.md §1); tests-first (§2).
