## MODIFIED Requirements

### Requirement: an on-serve filesystem watcher auto-drives reconcile on out-of-band edits

a2kay SHALL register an on-serve filesystem-watcher service (a2kit ADR-0030
`serve_services`) that watches the vault root for out-of-band `.md` changes and, on
a debounced burst, reconciles in-process — refreshing the index and publishing the
resulting `ChangeEvent`s so reactive jobs fire. The watcher SHALL skip non-`.md` files,
`*.distilled.md` overlays, and anything under `.a2kay/` other than kind definitions. It
SHALL run under `serve` regardless of whether an internal spoke is present (freshness needs
no spoke); reactive jobs fired off detected edits still require the spoke via the scheduler
service.

The watcher SHALL reconcile only the paths in the burst. A path that names a directory SHALL
cover the files under it and the indexed entities whose path is under it. The watcher SHALL
NEVER scan the whole vault for an entity burst; a full scan runs only for boot catch-up and a
manual `admin.reconcile`. A kind-definition change still re-indexes the vault.

a2kay SHALL record each path its own writes touched, with a hash of the file's bytes (or its
absence), when the write's outermost write scope exits, whether or not history is configured.
The watcher SHALL drop a burst path whose current bytes (or absence) match that record, and
SHALL run no reconcile for a burst left empty. The watcher SHALL filter and reconcile a burst
while holding the write guard, so a write still in progress finishes, and is recorded, first.
A record SHALL expire after 30 seconds. a2kay's own writes therefore never re-fire events and
never cost a vault scan.

Each debounced burst SHALL also be committed to history as one "external edit" batch
(vault-history), inside the write scope, after the reconcile — including a burst made only of
a2kay's own writes. The watcher SHALL start only after the boot recovery commit. The watcher
SHALL be cancelled cleanly on serve shutdown.

#### Scenario: an out-of-band edit is auto-reconciled without a manual step

- **GIVEN** a served vault with a tracked, indexed entity
- **AND** the on-serve fs-watcher running
- **WHEN** the entity's file is modified directly on disk (an editor), bypassing every a2kay verb
- **THEN** the watcher detects the change and reconciles in-process
- **AND** the entity's `updated` `ChangeEvent` is published (which reactive triggers can match), with no manual `admin reconcile` call
- **AND** the change is committed as one "external edit" commit

#### Scenario: a quiet vault produces no phantom events

- **WHEN** the fs-watcher runs over a vault with no out-of-band edits
- **THEN** it publishes no `ChangeEvent`, does not run reconcile on its own, and makes no commit

#### Scenario: an a2kay write costs no reconcile

- **GIVEN** a served vault and the fs-watcher running
- **WHEN** `entity.create` writes note "Fabrikam kickoff"
- **AND** the watcher's burst for that write fires
- **THEN** the watcher runs no reconcile and publishes no `ChangeEvent`
- **AND** no "external edit" commit is made

#### Scenario: a hand edit reconciles only its own path

- **GIVEN** a served vault of indexed entities
- **WHEN** person "Robin Vale" is edited in an editor
- **THEN** the reconcile is scoped to exactly `People/robin-vale.md`, never the whole vault
- **AND** the `updated` event for `person/robin-vale` is published

#### Scenario: a hand delete is reconciled from the burst

- **GIVEN** an indexed company "Fabrikam"
- **WHEN** its file is deleted in a file manager
- **THEN** the `deleted` event for `company/fabrikam` is published and its node is pruned

#### Scenario: a deleted folder prunes the entities under it

- **GIVEN** a folder holding three indexed notes
- **WHEN** the folder is deleted and the burst names only the folder
- **THEN** all three nodes are pruned and three `deleted` events are published

#### Scenario: a hand edit after an a2kay write is not mistaken for it

- **GIVEN** `entity.update` wrote person "Robin Vale" and its write scope exited
- **WHEN** within 30 seconds the same file is edited in an editor
- **THEN** the watcher reconciles it and publishes its `updated` event

#### Scenario: a burst that arrives before the write finishes waits for it

- **GIVEN** an `entity.create` of note "Fabrikam kickoff" whose write scope has not exited yet
- **WHEN** the watcher's burst for its path fires
- **THEN** the watcher waits for the write scope to exit
- **AND** then drops the path as an own write, runs no reconcile and publishes no `ChangeEvent`
