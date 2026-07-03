## Why

`profile_regen` (just shipped) fires on `profile.updated`, but that event only comes from a2kay's **own** write path. A git-pulled or otherwise out-of-band kernel edit goes through `reconcile`, which re-indexes **silently** — it publishes no `ChangeEvent`. So the trigger dispatcher is blind to exactly the edits ADR 0025 named as the real out-of-band path (git sync on the serving instance). ADR 0025 deferred "reactive-on-pull" *until a concrete job needs it*; `profile_regen` is that job. This change closes the loop between change-events (ADR 0024), profile-regen, and the git-only sync model (ADR 0025): a pulled `Profile/me.md` edit regenerates the distilled overlay.

## What Changes

- **`reconcile` emits divergence events.** For each real divergence it finds, `reconcile` publishes one `ChangeEvent`: `created` → `created`, `modified` → `updated`, `deleted` → `deleted`. Orphans are excluded (not entities), and `*.distilled.md` is already reconcile-skipped (so overlays make no noise and there is no self-trigger loop). Each event carries the resolved `kind`/`id`/`uri`/`instance`.
- **The reconciler resolves what changed; the router publishes.** `reconciler.reconcile(...)` gains an `on_change` callback so it can report each divergence (resolving `kind`/`id` from the path via `file_pattern`, and capturing **deleted** node identity *before* it prunes the node). `AdminRouter.reconcile` wires that callback to publish on the shared `ChangeEventBus` — mirroring the EntityRouter resolve-then-publish split. The bus is injected into `AdminRouter` (it currently isn't).
- **Emission fires triggers only in-process under serve.** A `ChangeEvent` only reaches the dispatcher when reconcile runs in the serve process (where the folded service subscribed to the bus). A standalone one-shot CLI `admin reconcile` publishes to a dispatcher-less bus and fires nothing — consistent with change-events' "a CLI verb attaches no dispatcher" rule. To give a real in-process path, **`reconcile` is exposed on the serve surface** (no longer CLI-only) so a running server can reconcile on demand and the dispatcher fires. (Wiring the actual git `post-merge` hook is out of scope — ADR 0017 v0.2.)
- **Bursts coalesce.** A single pull can change hundreds of files. v0.1 emits one event per divergence and relies on the folded dispatcher's shared in-flight set to coalesce per job (a job matched by 50 events fires once, not 50×) rather than batching.

## Capabilities

### New Capabilities
<!-- None. Reuses change-events' bus + ADR 0024's dispatcher; extends reconcile. -->

### Modified Capabilities
- `surface-reconciler`: the existing "Reconciler detects and surfaces outside edits" requirement is extended — `reconcile` now publishes a `ChangeEvent` per created/modified/deleted divergence, and is invocable in-process under serve so the trigger dispatcher fires on out-of-band (git-pulled) edits.

## Impact

- **Code:** `reconciler.reconcile` gains an optional `on_change` callback (and resolves kind/id per divergence, deleted-before-prune); `AdminRouter` gains the shared `ChangeEventBus` (injected in `build_components`) and its `reconcile` verb publishes via the callback; `reconcile`'s surface widens from CLI-only to include the serve surface.
- **Reuse, build nothing new:** `ChangeEventBus`/`ChangeEvent`, the folded `make_job_trigger_service` dispatcher (ADR 0024), `ReconcileReport` + `reconciler.scan`, `file_pattern.reverse_match`.
- **Out of scope (follow-on):** full `admin.git_*` verbs + the `post-merge` hook installer (ADR 0017 v0.2); the FS-watcher daemon (ADR 0025 dropped); batching pulled-event bursts beyond the existing coalescing.
- **Posture note:** exposing `reconcile` (an idempotent operator verb) on the serve surface lets any connected client trigger a vault rescan; acceptable for the single-tenant personal-KB model, called out in design risks.
- **DoD:** whole-codebase `make check` green per AGENTS.md §1; tests-first per §2 (verbs async, `asyncio.run`).
