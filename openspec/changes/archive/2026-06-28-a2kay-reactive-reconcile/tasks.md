## 1. Reconciler emits divergences via callback (tests-first)

- [x] 1.1 Extend `tests/services/test_reconciler.py`: with an `on_change` callback, a modified file yields `(kind, id, uri, "updated")`; a created file yields `(..., "created")`; a deleted file yields `(..., "deleted")` and the callback fires BEFORE the node is pruned (assert the uri/kind/id are still resolvable in the callback); an orphan yields NO callback.
- [x] 1.2 Add an `on_change=None` keyword param to `reconciler.reconcile(vault, schemas, store, *, on_change=None)`. Resolution uses the GRAPH NODE as the authority (robust for fixed patterns with no `{id}`): created/modified looked up by path AFTER reindex; deleted captured from the node BEFORE `delete_node`. Orphans get no call. `scan` stays pure.
- [x] 1.3 Run the reconciler tests green; confirm existing reconcile/scan tests still pass (signature is back-compat: `on_change` defaults to None). — 12 passed.

## 2. AdminRouter wiring + publish (tests-first)

- [x] 2.1 Add a router test: `AdminRouter.reconcile` with a wired `ChangeEventBus` publishes a `ChangeEvent` per created/modified/deleted divergence (right op + uri), nothing for orphans; with no bus wired, reconcile still works and publishes nothing.
- [x] 2.2 Inject `events: ChangeEventBus | None = None` into `AdminRouter.__init__` (store `self._events`); add a `_publish_change(...)` helper mirroring EntityRouter (no-op when `self._events is None`); have `reconcile` pass `on_change=self._publish_change` building the `ChangeEvent` with `self._layout.instance` + `now(UTC)`.
- [x] 2.3 Wire the shared `events` bus into `AdminRouter` in `build_components` (the same instance the dispatcher subscribes to). Used `self._layout.instance` (already available) for the event instance.

## 3. Expose reconcile on the serve surface (tests-first)

- [x] 3.1 Adjusted `test_admin_verbs_are_cli_only` to exempt `reconcile`, and added `test_reconcile_is_on_the_remote_surface` asserting it's on the MCP surface.
- [x] 3.2 Changed `admin.reconcile` from `@a2kit.write(surfaces=_CLI)` to default all-surfaces (like the entity write verbs). `reindex` and the other operator verbs stay CLI-only.

## 4. End-to-end proof

- [x] 4.1 Write `tests/test_reactive_reconcile_e2e.py` (inline job per the scheduler/change-events pattern — avoid a2lint RG001): under serve with the `0600` spoke + trusted vault + dispatcher subscribed, create a tracked `note`, mutate its file ON DISK out-of-band (direct file write, bypassing the entity router), call `admin_router.reconcile()` IN-PROCESS → `note.updated` published AND the inline `note.updated`-triggered job fires through the loopback spawner (lease minted, write lands in the core), run recorded, lease revoked.
- [x] 4.2 Negative case covered by the dispatcher's existing `test_non_matching_event_fires_nothing` (a non-matching event fires nothing) + the admin `test_reconcile_emits_nothing_for_orphans` (orphans publish nothing).

## 5. Gate + decision sync

- [x] 5.1 Whole-codebase `make check` green per AGENTS.md §1 (ruff check + ruff format + ty + a2lint + pytest, no carve-outs). — 399 passed, 2 opt-in skips.
- [x] 5.2 Updated ADR 0025: the "reactive-on-pull" deferral is marked DELIVERED (reconcile emits ChangeEvents; reconcile widened to all-surfaces so in-serve reconcile fires triggers; reuses ADR 0024 bus). Backlog's daemon line already points here.
