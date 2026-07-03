## Context

`intro`'s `memory` section (`services/discovery.py::memory_section`) returns live recently-touched entities **plus** an optional `context` string read from `.a2kay/context.distilled.md` (`layout.context_distilled_path`) when that file exists and is not a stub. The path and reader shipped with `a2kay-discovery`; no writer exists, so `context` is always `None` and the section runs degraded.

`a2kay-profile-regen` established the pattern this reuses wholesale:
- A bundled job `bootstrap/jobs/profile_regen.py` (`__a2kay_job__` meta with `schedule`, `needs:["llm"]`, `timeout_seconds`), `run(ctx)` reads via `ctx`, calls `ctx.llm.complete(...)`, writes an overlay via a ctx primitive, returns a small dict.
- The overlay-write primitive `entity.write_distilled` is `@a2kit.write()` + `@audited` + `@serialized_write`, deliberately **un-indexed and event-free** (no reindex, no search, no `ChangeEvent`) so a regen job can never re-fire on its own output.
- It is exposed on both `JobContext` (DirectCtx, `_run(self._entity.write_distilled(...))`) and `LoopbackCtx` (`_call("entity_write_distilled", ...)`), so under serve the write funnels back through the one single-writer core over the internal spoke and the subprocess opens no store.
- Bundled jobs are installed by a `BOOTSTRAP_JOB_NAMES` copy loop in `bootstrap/install.py`.

The blocker: `write_distilled` is **entity-anchored** — it resolves `_existing_path(kind, id)` and writes `anchor.stem + ".distilled.md"` beside the entity file. `.a2kay/context.distilled.md` is a fixed meta path with **no anchor entity**, so `write_distilled` cannot target it.

## Goals / Non-Goals

**Goals:**
- A bundled `intro-regen` job that distills a short "active context" brief and writes `.a2kay/context.distilled.md`, so `intro`'s memory section serves a real overlay.
- A minimal fixed-path context-overlay write primitive with the same un-indexed/event-free/single-writer/loopback properties as `write_distilled`.
- Stay offline-testable and single-writer-safe, mirroring profile-regen's discipline.

**Non-Goals:**
- Changing `intro`'s read side (the memory section already consumes the overlay when present — untouched).
- Generalizing `write_distilled` into a path-taking primitive (rejected below).
- A trigger on the job (schedule-only — decided below).
- Any end-user-facing agent verb for editing the context overlay; the writer is an internal regen primitive (consistent with `write_distilled`'s role, even though both ride all-surfaces for loopback reachability).
- `profile.suggest()`, MCP resources / `kay://` (separate, later).

## Decisions

**D1 — New `write_context_overlay` verb on `MetaRouter`, not a generalized `write_distilled`.**
Add `MetaRouter.write_context_overlay(*, body, frontmatter=None)`: `@a2kit.write()` + `@audited("meta.write_context_overlay")` + `@serialized_write`, writing `layout.context_distilled_path` via `frontmatter_io.write`, returning a small `WriteResult` (path + version). Un-indexed and event-free by construction (it simply writes the file; no reindex/search/`ChangeEvent`).
- *Why MetaRouter:* it is the discovery router, it already holds `layout` and already *reads* `context_distilled_path` in `memory_section`. Co-locating the writer keeps the overlay's read and write in one owner.
- *Why not generalize `write_distilled`:* the crux warned against it. `write_distilled`'s safety property is "can only ever append `.distilled.md` to an existing entity file, never clobber a kernel." A path-taking variant dilutes that invariant. Two small, single-purpose primitives are clearer than one path-polymorphic one.
- *Why not AdminRouter:* admin verbs are CLI-only by convention, and CLI-only verbs are **off the HTTP internal spoke** (see D2) — a loopback job could not reach it. Making an admin verb all-surfaces would break that router's "operator-only kit" contract and expose a write on the MCP agent surface anyway.

**D2 — All-surfaces (`@a2kit.write()`), because the loopback spoke is HTTP.**
Under serve, a job calls back over a2kit's internal spoke, which is the HTTP/API surface (`build_http_app(runtime, auth_target="internal")`). CLI-only verbs are not on it. `write_distilled` is plain `@a2kit.write()` (all surfaces) for exactly this reason, and `write_context_overlay` follows suit. *Trade-off:* this also exposes the verb on the public MCP surface, so an agent could in principle call it. Accepted as consistent with the existing `write_distilled` precedent; the overlay is regen-only by convention and harmless (un-indexed, reconcile-skipped). Narrowing to an `api`-only surface to hide it from MCP is a possible future refinement, not v0.1.

**D3 — `MetaRouter` gains the shared `WriteGuard`.**
`serialized_write` requires `self._write_guard`. `MetaRouter` is currently read-only and has none. Inject the **same** `WriteGuard` instance already shared by `EntityRouter` (built once in `build_components`, `app.py:111`) so every writer — entity, overlay, spoke job, agent — serializes through one lock. Wire `write_guard=write_guard` into the `MetaRouter(...)` construction (`app.py:129`).

**D4 — ctx exposure mirrors `write_distilled` exactly.**
`JobContext` gains a `meta_router` constructor param (`self._meta`) and `write_context_overlay(**kwargs) -> _run(self._meta.write_context_overlay(**kwargs))`; `jobsdk.py:64` passes `meta_router=components.meta_router`. `LoopbackCtx.write_context_overlay(**kwargs) -> self._call("meta_write_context_overlay", **kwargs)` (spoke verb name is `<slug>_<verb>` = `meta_write_context_overlay`, matching the `entity_write_distilled` convention). No `_RESPONSE_MODELS` entry needed unless a test relies on attribute access on the result (the job only reads `.path`/length; add a mapping only if required).

**D5 — Schedule-only, no trigger.**
`__a2kay_job__ = {"name": "intro-regen", "schedule": "1d", "needs": ["llm"], "timeout_seconds": 300}` — no `triggers`. The memory overlay is a *periodic digest* of recent activity, not a reaction to one entity edit. A per-entity trigger (e.g. `note.updated`) would fire on every note edit and re-distill the whole digest each time — chatty and semantically wrong. The folded dispatcher's coalescing would bound a triggered variant, but digest semantics simply do not need reactivity. (profile-regen differs because a kernel *is* a single entity whose `profile.updated` edit should reflect promptly.)

**D6 — What the job distills.**
`run(ctx)` gathers a light, deterministic sample of recent activity using the ctx surface available to jobs: recently-touched / highest-volume entities via `ctx.list(kind=..., limit=...)` (as profile-regen samples notes) and any active-focus signal cheaply derivable from `ctx.graph`. It builds a prompt, `narrative = ctx.llm.complete(prompt).strip()`, then `ctx.write_context_overlay(body=narrative)`, returning `{distilled: True, recent: N, distilled_chars: len}`. If there is nothing to summarize (empty vault), it is a clean no-op (`{distilled: False, reason: "no_activity"}`), never an error — matching profile-regen's no-kernel no-op.

## Risks / Trade-offs

- **[Self-trigger loop — the job's own write re-fires it] → Mitigation:** `write_context_overlay` is event-free (publishes no `ChangeEvent`) and the file is `*.distilled.md` which the reconciler already skips; plus the job is schedule-only (no trigger at all). Triply safe.
- **[All-surfaces write is agent-reachable on MCP] → Mitigation:** accepted per D2 (matches `write_distilled`); overlay is un-indexed and regen-only. Future `api`-only narrowing noted.
- **[DuckDB single-writer collision in the e2e] → Mitigation:** the e2e job writes through the loopback spoke (opens no store); follow profile-regen's offline e2e — the job under test does NOT carry `needs:["llm"]` (or stubs `ctx.llm`) and writes a deterministic overlay. The LLM-prompt path is unit-tested separately with an llm stub.
- **[Memory section double-counts overlay vs recent] → Mitigation:** none needed — `memory_section` already returns `recent` (live) and `context` (overlay) as distinct fields; the overlay only populates the previously-`None` `context`. Confirmed by reading `discovery.py`.

## Migration Plan

Additive. New job file + new write primitive + ctx wiring; no schema or data migration. A fresh vault installs `intro_regen` via the bootstrap loop; existing vaults gain it on next bootstrap/install (or by dropping the file in `.a2kay/jobs/`). Rollback = remove the job file and the verb; the memory section returns to its degraded-but-fine fallback.

## Open Questions

- Exact recent-activity sources for the prompt (which kinds, how many) — finalize at implementation; profile-regen's "sample the highest-volume kind" is a fine starting point. Not blocking.
- Whether to add a `_RESPONSE_MODELS["meta_write_context_overlay"]` entry — only if a test asserts attribute access on the loopback result. Default: omit.
