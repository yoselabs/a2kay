## Why

`a2kay-discovery` shipped `intro` with a `memory` section that reads `.a2kay/context.distilled.md` and degrades to live recently-touched when it is absent. Nothing writes that overlay today, so the memory section is *permanently* degraded. `a2kay-profile-regen` already built the whole machine this needs (a bundled LLM job + the un-indexed/event-free overlay-write pattern + the bootstrap install loop + the folded scheduler). This is the "intro_regen now trivial on the same primitive" sliver flagged by ADR 0015 and the backlog. Building it closes discovery.

## What Changes

- Add a bundled job `bootstrap/jobs/intro_regen.py` (the twin of `profile_regen.py`): on a `1d` schedule it gathers recent activity / recently-touched entities, asks the LLM to distill a short "active context" brief, and writes it to `.a2kay/context.distilled.md`. It NEVER mutates real entities and writes only the un-indexed overlay.
- Add a **fixed-path context-overlay write primitive** (the existing `entity.write_distilled` is entity-anchored — it appends `.distilled.md` to an entity file and cannot target `.a2kay/context.distilled.md`, which has no anchor entity). The new verb lives on `MetaRouter` (the semantic owner of discovery artifacts; it already reads this path in `memory_section`), is un-indexed and event-free (so reconcile keeps skipping `*.distilled.md` and there is no self-trigger loop), and is exposed on the job `ctx` (DirectCtx + LoopbackCtx) exactly as `write_distilled` is, so a serve job's write funnels through the single-writer core over the loopback spoke.
- Register `intro_regen` in the bootstrap pack (`BOOTSTRAP_JOB_NAMES`) so a fresh vault installs it.
- **Schedule-only, no trigger** (decided in design): the memory overlay is a periodic digest of recent activity, not a reaction to a single entity edit; a per-entity trigger would be chatty and a poor semantic fit.

## Capabilities

### New Capabilities
- `intro-regen`: the bundled job that distills `.a2kay/context.distilled.md` from recent activity on a schedule, via the LLM, writing only the overlay and never an entity; offline/no-LLM degrades cleanly; bundled in the bootstrap pack.

### Modified Capabilities
- `distilled-overlay`: ADD a fixed-path context-overlay write primitive (`.a2kay/context.distilled.md`) alongside the existing entity-anchored `write_distilled` — un-indexed, event-free, single-writer, and reachable from the job ctx — so a non-entity overlay can be written through the core.

## Impact

- `src/a2kay/bootstrap/jobs/intro_regen.py` (new) + `bootstrap/install.py` (`BOOTSTRAP_JOB_NAMES` += `intro_regen`; idempotent install count 21 → 22).
- `src/a2kay/routers/meta.py` — new `write_context_overlay` write verb; `MetaRouter.__init__` gains the shared `WriteGuard`; added to its `tools` tuple.
- `src/a2kay/app.py` — inject `write_guard=` into `MetaRouter` construction.
- `src/a2kay/services/jobs/ctx.py` — `JobContext` gains `meta_router` + `write_context_overlay`; `LoopbackCtx` gains `write_context_overlay` → `_call("meta_write_context_overlay", ...)`.
- `src/a2kay/jobsdk.py` — pass `meta_router=components.meta_router` into `JobContext`.
- No read-side change: `services/discovery.py` `memory_section` already consumes the overlay when present.
- Depends only on already-shipped pieces (LLM adapter, folded scheduler, bootstrap loop). No new third-party deps.
