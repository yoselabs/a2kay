## Why

The scheduler and change-events machinery ([[ADR 0024]]) is built and proven by e2e tests, but **no real job consumes it** — the only thing that declares a trigger is a test fixture. At the same time, ADR 0016's identity model ships only its first layer: `Profile/me.md` (the declared kernel) and an inert `me.distilled.md` stub. The emergent overlay (layer 2) was always "a Phase-2 regen job." Building that job now does double duty: it turns the trigger substrate into delivered value and completes the identity story, while surfacing the one genuine gap (there is no way to write a `*.distilled.md` overlay through the core).

## What Changes

- **New primitive — overlay write.** Add a write-through-core verb that writes an entity's `*.distilled.md` sibling overlay. It resolves the overlay path from the entity's own resolved file (so it can only ever append `.distilled.md` and never clobber the kernel), audits the write, but **skips graph/search indexing** (overlays are indexer-skipped) and **publishes no ChangeEvent** (a distilled write must not feed the trigger bus, or regen could self-loop). Exposed on the job ctx (direct + loopback) so a job can call it.
- **New job — `profile_regen`.** A bundled job that reads the kernel (`profile/me`), the backlinks projecting identity, and recent activity, distills them via the LLM (`needs: ['llm']`, claude-code-cli default), and writes `Profile/me.distilled.md`. It **never mutates the kernel** (silent-mutation stays out of scope; the future `profile.suggest()` proposes kernel edits for user approval).
- **Firing exercises both folded paths.** The job declares `schedule: 1d` (periodic distillation of accreted activity) **and** `triggers: ["profile.updated"]` (prompt regen when the kernel is hand-edited via the update verb). One job with both a schedule and a trigger proves ADR 0024's overlap-suppression keeps it from double-firing. A per-write `*.updated` trigger is explicitly rejected as absurdly expensive for an LLM job.
- **Bundling.** Ship `profile_regen` in the bootstrap jobs pack so a fresh vault has it. It interoperates with the foundation-shipped `me.distilled.md` stub + indexer-skip: while the overlay is a stub, `intro` falls back to the kernel; the first regen replaces the stub and `intro` then reads the real overlay.

## Capabilities

### New Capabilities
- `distilled-overlay`: the reusable overlay-write primitive — a core verb (and ctx exposure) that writes an entity's `*.distilled.md` sibling through the single-writer core, audited, un-indexed, event-free, refusing to anchor on a non-existent entity. Generalizes to context/intro overlays later; profile is the v0.1 caller.
- `profile-regen`: the bundled `profile_regen` job — distills `Profile/me.distilled.md` from kernel + backlinks + recent activity via the LLM, never mutating the kernel, fired by `schedule: 1d` and `triggers: ["profile.updated"]`, shipped in the bootstrap jobs pack.

### Modified Capabilities
<!-- None. The overlay write is a distinct new behavior (own capability), not a change to entity-crud's requirements. discovery-handshake already reads a real me.distilled.md when present (no requirement change). -->

## Impact

- **Code:** `EntityRouter` gains the overlay-write verb (own resolution + atomic write + audit; no index, no event); `JobContext`/`LoopbackCtx` gain a ctx passthrough (loopback adds a spoke verb); a new bundled `bootstrap/jobs/profile_regen.py`; bootstrap install copies the job into the vault jobs dir.
- **Reuse, build nothing new:** `JobSpawner`, `RunHistoryStore`, the trust gate, the loopback ctx, the folded `make_job_trigger_service`, `select_provider` (LLM), and the discovery read-path (already prefers a real overlay).
- **Out of scope (follow-on):** `profile.suggest()` kernel-edit proposals (ADR 0016 layer 3); separate intro/context regen jobs (the overlay primitive makes them trivial later); reactive-on-git-pull emission (ADR 0025 defers it).
- **DoD:** whole-codebase `make check` green per AGENTS.md §1 (ruff + format + ty + a2lint + pytest, no carve-outs); tests-first per §2 (verbs async, `asyncio.run`, not pytest-asyncio).
