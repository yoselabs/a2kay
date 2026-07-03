## 1. Context-overlay write primitive on MetaRouter (tests-first)

- [x] 1.1 Add `tests/routers/test_meta_write_context_overlay.py`: `MetaRouter.write_context_overlay(body=...)` writes `.a2kay/context.distilled.md` (`layout.context_distilled_path`) with that body; requires no anchor entity; returns a result carrying the overlay path. Assert the graph has no node for the overlay and (with a change bus wired) no `ChangeEvent` is published.
- [x] 1.2 Add `write_context_overlay(*, body, frontmatter=None)` to `MetaRouter`: `@a2kit.write()` + `@audited("meta.write_context_overlay")` + `@serialized_write`; write `layout.context_distilled_path` via `frontmatter_io.write(Document(...))`; return a `WriteResult` (path + `version.compute_version(doc)`); add it to the `tools` tuple. Do NOT reindex, touch search, or publish a change event.
- [x] 1.3 Inject the shared `WriteGuard` into `MetaRouter`: add `write_guard: WriteGuard` to `__init__` (store `self._write_guard`); pass `write_guard=write_guard` at the `MetaRouter(...)` construction in `app.py`. Run the new tests green.

## 2. Job ctx exposure — DirectCtx + LoopbackCtx (tests-first)

- [x] 2.1 Extend `tests/services/jobs/test_loopback_ctx.py` (and the DirectCtx test if present): `ctx.write_context_overlay(body=...)` maps to the `meta_write_context_overlay` spoke verb under loopback, and to `meta_router.write_context_overlay` under DirectCtx.
- [x] 2.2 `JobContext`: add `meta_router` constructor param (`self._meta`) and `write_context_overlay(**kwargs) -> _run(self._meta.write_context_overlay(**kwargs))`. `LoopbackCtx`: add `write_context_overlay(**kwargs) -> self._call("meta_write_context_overlay", **kwargs)`.
- [x] 2.3 Pass `meta_router=components.meta_router` into `JobContext(...)` at `jobsdk.py`. Run ctx tests green.

## 3. The intro-regen job (tests-first)

- [x] 3.1 Add `tests/services/jobs/test_intro_regen.py`: with a stub `ctx` (stub `llm`, stub `list`/`graph`, recording `write_context_overlay`), `run(ctx)` gathers recent activity, calls `ctx.llm.complete`, and writes the returned brief via `ctx.write_context_overlay`; never calls create/update/move/delete. Empty-vault case is a clean no-op (`distilled: False`).
- [x] 3.2 Add `src/a2kay/bootstrap/jobs/intro_regen.py` modeled on `profile_regen.py`: `__a2kay_job__ = {"name": "intro-regen", "schedule": "1d", "needs": ["llm"], "timeout_seconds": 300}` (NO `triggers`); `run(ctx)` samples recent activity via `ctx.list(...)` / `ctx.graph`, builds a prompt, `ctx.llm.complete(...).strip()`, `ctx.write_context_overlay(body=...)`, returns a small dict; clean no-op on no activity.

## 4. Bootstrap install (tests-first)

- [x] 4.1 Extend `tests/test_bootstrap.py`: assert `intro_regen` is installed into `.a2kay/jobs/`, install is idempotent, and bump the idempotent install count assertion (21 → 22).
- [x] 4.2 Add `"intro_regen"` to `BOOTSTRAP_JOB_NAMES` in `bootstrap/install.py`.

## 5. End-to-end proof (offline, single-writer-safe)

- [x] 5.1 Add `tests/test_intro_regen_e2e.py` reusing the profile-regen offline e2e pattern: under serve with the spoke + trusted vault, an inline job that does NOT carry `needs:["llm"]` (or stubs `ctx.llm`) writes a deterministic brief via `ctx.write_context_overlay`; assert the overlay file lands at `.a2kay/context.distilled.md` written by the core (job subprocess opens no store), and that `intro`'s `memory` section then returns a non-null `context`.

## 6. Gate

- [x] 6.1 Whole-codebase `make check` green per AGENTS.md §1 (ruff check + ruff format + ty + a2lint + pytest, no carve-outs).
- [x] 6.2 Update the a2kay backlog: flip discovery sliver (2) `intro_regen` to DELIVERED; note discovery is now fully closed.
