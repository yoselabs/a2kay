## Context

`reconciler.reconcile(vault, schemas, store)` is files-canonical catch-up (ADR 0022): it scans by content hash, classifies divergence (`created` / `modified` / `deleted` / `orphan`), prunes vanished nodes, and re-indexes — all silently. `admin.reconcile` exposes it CLI-only. Meanwhile change-events (ADR 0024) gives a `ChangeEventBus` and a folded serve-only dispatcher that fires trigger-matching jobs; `profile_regen` consumes `profile.updated`. The gap: out-of-band edits (the git-pull path ADR 0025 settled on) reach the vault through reconcile, which never publishes — so triggers never see them.

`AdminRouter` is constructed in `build_components` without the bus; `EntityRouter` already gets the shared `events`. The dispatcher subscribes to that same `events` instance under serve.

## Goals / Non-Goals

**Goals:**
- `reconcile` publishes a `ChangeEvent` per real divergence (created/modified/deleted), resolved to kind/id/uri.
- When reconcile runs in-process under serve, those events fire the trigger dispatcher (e.g. a pulled kernel edit → `profile.updated` → `profile_regen`).
- A standalone CLI reconcile stays correct and silent (no dispatcher → fires nothing).

**Non-Goals:**
- The git `post-merge` hook installer and `admin.git_*` verbs (ADR 0017 v0.2).
- The FS-watcher daemon (ADR 0025 dropped) and any polling loop.
- Batching/queueing a pull's event burst beyond the dispatcher's existing per-job coalescing.

## Decisions

**D1 — Reconciler reports divergences via an `on_change` callback; it does not import the bus.** `reconcile(vault, schemas, store, *, on_change=None)` gains an optional callback `on_change(kind, id, uri, op)`. The reconciler is the authority on *what diverged* and on *path → entity* resolution (it already runs `file_pattern` matching), so it resolves `kind`/`id`/`uri` for each `created`/`modified`/`deleted` path and invokes the callback. Crucially it captures **deleted** node identity from the graph node **before** it prunes that node (the prune loop already has the node in hand). `orphan` paths get no callback (not entities). This keeps `reconciler` decoupled from `core.events` and mirrors the EntityRouter split: helper resolves, verb publishes.

**D2 — `AdminRouter` owns the bus and publishes.** Inject the shared `ChangeEventBus` into `AdminRouter` (added in `build_components`, same `events` the dispatcher subscribes to). `AdminRouter.reconcile` passes `on_change=lambda kind, id, uri, op: self._publish_change(...)`, building the `ChangeEvent` with the router's `instance` and `now(UTC)` exactly as EntityRouter does. With no bus wired (unit construction / standalone CLI without serve), publishing is a no-op — honest and matching change-events' "CLI verb attaches no dispatcher" rule.

**D3 — Op mapping.** `created` → `created`, `modified` → `updated`, `deleted` → `deleted`. No `moved` (reconcile cannot tell a move from a delete+create across a rescan; it reports the pair, which is correct and lets triggers react to both ends). For `profile_regen`: a pulled kernel **edit** is `modified` → `updated` → `profile.updated` → fires. A brand-new pulled profile is `created` → `profile.created`, which `profile_regen` does **not** trigger on (it only declares `profile.updated`) — acceptable; the next schedule tick distills it, and a job that wanted create-reactivity would declare `profile.created`.

**D4 — In-process firing: widen reconcile's surface.** Events fire triggers only when reconcile runs in the serve process. The realistic vector (a git `post-merge` hook) is an external process, so `reconcile` is exposed on the **serve surface** (change `@a2kit.write(surfaces=_CLI)` → default all-surfaces, like the entity write verbs) so a running server can be asked to reconcile in-process and the dispatcher fires. The hook calls the running server rather than spawning a blind CLI; the hook installer itself is out of scope (ADR 0017 v0.2). The standalone CLI verb remains available (silent emission). The e2e proves the capability by invoking `admin_router.reconcile()` directly in-process under serve — no surface round-trip needed to prove event → trigger.

**D5 — Bursts rely on existing coalescing.** A pull changing N files emits N events. The folded dispatcher's shared in-flight set already collapses repeated matches of the same job into one run (ADR 0024). v0.1 emits every divergence and leans on that, rather than adding a batching layer.

## Risks / Trade-offs

- **Surface posture** — exposing `reconcile` (idempotent, non-destructive, but a full vault rescan) on the serve surface lets any connected client trigger it. Acceptable for the single-tenant personal-KB model; if multi-tenant lands (a v1 candidate), reconcile should move behind operator auth. Noted, not gated.
- **Event burst** — a large pull fans out many events; mitigated by per-job coalescing, but a vault with many distinct trigger jobs could still see a spike of (bounded) job runs. The LLM-cost-sensitive jobs (profile_regen) coalesce to one run regardless.
- **Deleted-before-prune ordering** — the callback for `deleted` MUST fire before `store.delete_node`, or the uri/kind/id are lost. Pin this with a test that asserts a `deleted` event carries the right uri.
- **Modified detection fidelity** — reconcile flags `modified` by content-hash mismatch vs the indexed node; this is exactly what should fire `updated`, so no extra work, but a no-op rewrite (same bytes) correctly emits nothing.
