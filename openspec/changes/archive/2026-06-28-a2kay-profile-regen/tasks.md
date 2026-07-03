## 1. Overlay-write primitive (tests-first)

- [x] 1.1 Write `tests/routers/test_entity_write_distilled.py`: writing `profile/me` overlay creates `Profile/me.distilled.md`, leaves `me.md` byte-for-byte unchanged, derives the sibling path from the entity's resolved file (stem + `.distilled.md`).
- [x] 1.2 Add tests: missing anchor entity → typed `not_found`, nothing written; overlay write creates no graph node and triggers no `_search_update`; overlay write publishes no `ChangeEvent` (subscriber on the bus is not invoked); overlay write emits an audit entry.
- [x] 1.3 Implement `EntityRouter.write_distilled(kind, id, body, frontmatter=None)`: `@audited("entity.write_distilled")` + `@serialized_write`; resolve the entity path as `read` does (require existence, else `not_found`); write `path.with_name(path.stem + ".distilled.md")` via `frontmatter_io.write`; do NOT call `_search_update`, do NOT call `_publish_change`.
- [x] 1.4 Run the new tests green; confirm no regression in existing entity tests.

## 2. ctx exposure (tests-first)

- [x] 2.1 Extend `tests/services/jobs/` ctx tests: `JobContext.write_distilled` delegates to `entity_router.write_distilled`; `LoopbackCtx.write_distilled` invokes the spoke verb `entity_write_distilled`.
- [x] 2.2 Add `write_distilled` to `JobContext` (direct → `entity_router`) and `LoopbackCtx` (→ `self._call("entity_write_distilled", ...)`), mirroring the existing read/create/update passthroughs.
- [x] 2.3 Verify the spoke surface exposes `entity_write_distilled` (registered via `@a2kit.write()`; proven end-to-end in Task 5).

## 3. The bundled `profile_regen` job (tests-first)

- [x] 3.1 Write `tests/services/jobs/test_profile_regen.py` driving the job's `run(ctx)` against a fake ctx (stub LLM returning a deterministic body): asserts it reads the kernel, gathers backlinks/activity, calls `ctx.write_distilled` with the distilled body, never calls `ctx.update`, and returns terse counts; no-kernel vault → no-op result, no overlay written.
- [x] 3.2 Implement `src/a2kay/bootstrap/jobs/profile_regen.py`: `__a2kay_job__ = {"name": "profile-regen", "schedule": "1d", "triggers": ["profile.updated"], "needs": ["llm"], "timeout_seconds": ...}`; `run(ctx)` per design D4 (kernel → backlinks/activity → LLM distill → `write_distilled`; never touch the kernel; return `{kernel_chars, backlinks, recent, distilled_chars}`).
- [x] 3.3 Keep the distillation prompt inside the job file (no extra bundled template); guard the `not_found` kernel path to a clean no-op (via `ctx.exists`).

## 4. Bootstrap bundling (tests-first)

- [x] 4.1 Write a bootstrap test: a freshly installed vault contains `profile_regen` in its jobs dir (discoverable with its schedule + trigger), and the vault is NOT trusted (trust gate unchanged, so the job will not run). (Absence of a real `me.distilled.md` is itself a stub per `_is_stub`, so `intro` falls back to the kernel — verified by the existing discovery tests.)
- [x] 4.2 Add the `bootstrap/jobs/` pack and wire `install.py` to copy it into the vault jobs dir, mirroring the `ontology/` + `templates/` copy mechanism (`BOOTSTRAP_JOB_NAMES`).

## 5. End-to-end proof

- [x] 5.1 Write `tests/test_profile_regen_e2e.py` (inline job per the scheduler/change-events pattern — NOT a second bundled sample, avoid a2lint RG001): under serve with the `0600` spoke + trusted vault, an `update` to `profile/me` publishes `profile.updated` → the folded dispatcher fires the regen job off-loop through the loopback spawner → `me.distilled.md` is written THROUGH the core (parent holds the single-writer DB) → `discovery.user_section` now reads the real overlay → run recorded in history, per-run lease revoked. (Inline job writes a deterministic overlay to stay offline; LLM logic unit-tested separately.)
- [x] 5.2 Assert the schedule path also fires the same job (the e2e drives `scheduler.tick()` for the schedule arm and the `profile.updated` event for the trigger arm — same job, one folded service). Coincident-tick no-double-fire is covered by the existing `test_already_running_job_is_not_double_fired` + `test_event_does_not_double_fire_in_flight_job` (shared in-flight set, ADR 0024).

## 6. Gate + decision sync

- [x] 6.1 Whole-codebase `make check` green per AGENTS.md §1 (ruff check + ruff format + ty + a2lint + pytest, no carve-outs). — 389 passed, 2 opt-in skips.
- [x] 6.2 Update `~/Documents/Knowledge/Projects/136-a2kay/backlog.md`: mark the profile/intro regen Phase-2 item as delivered (profile); note intro/context regen now trivial on the overlay primitive.
