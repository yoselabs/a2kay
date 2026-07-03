## Context

ADR 0024 folded time- and change-event triggers into one serve-only dispatcher; ADR 0016 defined identity as kernel (`Profile/me.md`) + distilled overlay (`Profile/me.distilled.md`, indexer-skipped, regen-only) + live layer. Foundation shipped the kernel, the overlay stub, the indexer-skip, and the discovery read-path (`discovery.user_section` reads `me.distilled.md` when it is not a stub, else falls back to the kernel). The trigger substrate has no real consumer, and the overlay has no producer.

The job ctx already exposes everything the regen logic *reads*: `ctx.read(kind="profile", id="me")`, `ctx.graph.backlinks`/`walk`, `ctx.list`, and `ctx.llm` (resolved per `needs: ['llm']` via `select_provider`, claude-code-cli default). The single missing piece is a way to *write* the overlay: `ctx.update(kind="profile", id="me")` writes the kernel `me.md`, never the sibling `me.distilled.md`, and overlays are not entities (no graph node, no file_pattern of their own).

## Goals / Non-Goals

**Goals:**
- A reusable overlay-write primitive that writes `<entity>.distilled.md` through the single-writer core, audited but un-indexed and event-free.
- The first real job (`profile_regen`) that produces `me.distilled.md` from kernel + backlinks + recent activity via the LLM, never mutating the kernel.
- Exercise ADR 0024's folded service with one job carrying both a `schedule` and a `trigger`.
- Bundle the job so a fresh, trusted vault distills its identity automatically.

**Non-Goals:**
- `profile.suggest()` kernel-edit proposals (ADR 0016 layer 3).
- Separate intro/context overlay jobs (the primitive makes them trivial later).
- Reactive-on-git-pull emission (ADR 0025 defers it).
- Per-write triggering of regen (LLM cost; explicitly rejected).

## Decisions

**D1 — Overlay write lives on EntityRouter as `write_distilled`.** EntityRouter already owns (kind,id)→path resolution, atomic `frontmatter_io.write`, `@serialized_write` (single-writer guard), and `@audited`. The overlay is a derived sibling of an entity's file, so this is its natural home. The verb resolves the entity's main path exactly as `read` does, **requires the entity to exist** (the overlay must anchor on a real kernel; missing entity → typed `not_found`), then writes `path.with_name(path.stem + ".distilled.md")`. Because it only ever appends the `.distilled.md` suffix to the resolved stem, it is *structurally* incapable of clobbering the kernel file — no separate "refuse kernel path" guard is needed.

**D2 — The overlay write skips indexing and emits no event.** Distilled overlays are indexer-skipped (`graph_indexer`, `reconciler` both special-case `*.distilled.md`), so `write_distilled` does **not** call `_search_update` and creates no graph node. It also does **not** call `_publish_change`: a distilled write must never reach the trigger bus, or `profile_regen` (triggered on `profile.updated`) could regenerate-on-its-own-output into a loop. The write is still `@audited` (accountability) and still `@serialized_write` (coordinates with concurrent writers). This is the one place we deliberately diverge from the create/update/delete/move "index + publish" post-commit shape.

**D3 — ctx exposure: `ctx.write_distilled(kind, id, body, frontmatter=None)`.** Added to `JobContext` (direct → `entity_router.write_distilled`) and `LoopbackCtx` (→ spoke verb `entity_write_distilled`). Under serve the job is loopback, so the write funnels over the `0600` spoke to the core — the child opens no store and touches no vault file directly, preserving the single-writer discipline proven by the scheduler/change-events e2es.

**D4 — `profile_regen` job shape.** `__a2kay_job__ = {"name": "profile-regen", "schedule": "1d", "triggers": ["profile.updated"], "needs": ["llm"], "timeout_seconds": ...}`. `run(ctx)`:
1. `ctx.read(kind="profile", id="me")` for the kernel body (typed `not_found` → return a no-op result; a vault without a profile simply has nothing to distill).
2. `ctx.graph.backlinks(kind="profile", id="me")` (+ optionally `walk`) for identity-projecting entities, and `ctx.list(...)` over recent activity.
3. Build a distillation prompt (kernel + the projected/recent material) and call `ctx.llm` to produce the narrative overlay.
4. `ctx.write_distilled(kind="profile", id="me", body=<narrative>)`.
5. Return a small JSON result for run history: `{kernel_chars, backlinks, recent, distilled_chars}` (counts, not content — history is a sidecar, keep it terse).

The job **never** calls `ctx.update` on the kernel.

**D5 — Firing proves the fold.** `schedule: 1d` drives periodic distillation (activity/backlinks drift even when the kernel is untouched); `triggers: ["profile.updated"]` drives a prompt regen when the kernel is hand-edited through the update verb. Both routes share ADR 0024's one in-flight set, so a schedule tick that lands while a trigger-fired run is in flight is suppressed, not stacked. A per-write `*.updated` trigger is rejected: it would fire an LLM job on every entity write.

**D6 — Bundling mirrors the existing bootstrap packs.** Bootstrap currently ships `ontology/` and `templates/`; add a `jobs/` pack (`src/a2kay/bootstrap/jobs/profile_regen.py`) and have `install.py` copy it into the vault jobs dir the same way. The job is present on a fresh vault but, per the trust gate, does **not** run until `admin trust_vault` is granted (expected and correct). While `me.distilled.md` remains the shipped stub, `intro` falls back to the kernel (`_is_stub`); the first successful regen replaces the stub and `intro` then reads the real overlay.

## Risks / Trade-offs

- **Self-trigger loop** — mitigated structurally by D2 (overlay write emits no event) and by the kernel/overlay split (the trigger is `profile.updated` on the kernel; the job writes the overlay, a different file that is not an entity).
- **a2lint RG001 (duplicate normalized body)** — the e2e job is written **inline** in the test (as with the scheduler/change-events e2es), not as a second bundled sample; the bundled `profile_regen.py` is the only copy in `src/`.
- **LLM in tests** — the e2e injects a stub LLM adapter (deterministic body) so `make check` stays offline and fast; the real `select_provider`/claude-code-cli path is exercised only at runtime. The job declares `needs: ['llm']`; tests resolve a fake.
- **Overlay generality vs scope** — `write_distilled` works for any entity (sibling derivation is generic), but only profile (and later context) is read by discovery. Non-profile overlays are harmless unused files in v0.1; this is intentional headroom, not dead code we must wire now.
- **Cost cadence** — `1d` is a default; if distillation proves cheap/valuable it can tighten, if noisy it can loosen. The schedule lives in the bundled job file, editable per vault.
