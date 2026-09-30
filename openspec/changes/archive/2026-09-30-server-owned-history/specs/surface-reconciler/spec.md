## MODIFIED Requirements

### Requirement: an on-serve filesystem watcher auto-drives reconcile on out-of-band edits

a2kay SHALL register an on-serve filesystem-watcher service (a2kit ADR-0030
`serve_services`) that watches the vault root for out-of-band `.md` changes and, on
a debounced burst, runs `admin.reconcile` in-process — refreshing the index and
publishing the resulting `ChangeEvent`s so reactive jobs fire. The watcher SHALL
skip non-`.md` files, `*.distilled.md` overlays, and anything under `.a2kay/` other
than kind definitions. It SHALL run under `serve` regardless of whether an internal
spoke is present (freshness needs no spoke); reactive jobs fired off detected edits
still require the spoke via the scheduler service. Because `reconcile` is content-hash
based, an edit a2kay itself already wrote and indexed produces no divergence, so the
watcher SHALL NOT re-fire events for a2kay's own writes.

Each debounced burst SHALL also be committed to history as one "external edit" batch
(vault-history), inside the write scope, after the reconcile. The watcher SHALL start only
after the boot recovery commit. The watcher SHALL be cancelled cleanly on serve shutdown.

#### Scenario: an out-of-band edit is auto-reconciled without a manual step

- **GIVEN** a served vault with a tracked, indexed entity
- **AND** the on-serve fs-watcher running
- **WHEN** the entity's file is modified directly on disk (an editor), bypassing every a2kay verb
- **THEN** the watcher detects the change and runs `reconcile` in-process
- **AND** reconcile publishes the entity's `updated` `ChangeEvent` (which reactive triggers can match), with no manual `admin reconcile` call
- **AND** the change is committed as one "external edit" commit

#### Scenario: a quiet vault produces no phantom events

- **WHEN** the fs-watcher runs over a vault with no out-of-band edits
- **THEN** it publishes no `ChangeEvent`, does not run reconcile on its own, and makes no commit
