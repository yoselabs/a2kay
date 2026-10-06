# surface-reconciler Specification

## Purpose
The vault is edited from outside a2kay — by a human in an editor, by git, by another tool — and the reconciler is how those edits are detected and folded back in. Under `serve` a filesystem watcher drives reconcile automatically on out-of-band edits, and reconcile fires triggers when it runs in-process, so an outside edit reaches the same reactive path an a2kay write would. Activity records the surface an edit originated from.

## Requirements

### Requirement: Reconciler detects and surfaces outside edits

The system SHALL provide `admin.reconcile` that scans the vault for divergence between on-disk files and the graph index: new files (created outside a2kay, e.g. in Obsidian), modified files (frontmatter/body changed since last index), deleted files, and `file_pattern` violations (orphans). It SHALL report these grouped by category and re-index the changed entities. It SHALL NEVER silently move or rename a file; pattern violations are reported as `orphan` for the user to resolve. For each created/modified/deleted divergence (NOT orphans), reconcile SHALL publish one `ChangeEvent` carrying the resolved `type`/`id`/`uri` and the mapped op (`created`→`created`, `modified`→`updated`, `deleted`→`deleted`); a `deleted` event SHALL carry the vanished entity's identity (captured before the node is pruned). Publishing is a no-op when no change bus is wired.

#### Scenario: Obsidian-created file is reconciled in

- **GIVEN** a user created `Notes/idea.md` directly in Obsidian
- **WHEN** `admin.reconcile` runs
- **THEN** the file is reported under `created`
- **AND** it is indexed into the graph
- **AND** its outgoing wikilinks become edges (pending if unresolved)

#### Scenario: Pattern violation reported as orphan, never auto-moved

- **GIVEN** a project README was dragged to a wrong folder in Obsidian, violating its `file_pattern`
- **WHEN** `admin.reconcile` runs
- **THEN** the file is reported under `orphan` with its expected pattern
- **AND** the file is NOT moved automatically

#### Scenario: A modified file publishes an updated event

- **GIVEN** a tracked entity's file was changed on disk outside a2kay's write path
- **WHEN** `admin.reconcile` runs with a change bus wired
- **THEN** a `ChangeEvent` with `op = "updated"` and that entity's `type`/`id`/`uri` is published

#### Scenario: A deleted file publishes a deleted event with its identity

- **WHEN** `admin.reconcile` finds a tracked file removed on disk
- **THEN** a `ChangeEvent` with `op = "deleted"` and the vanished entity's `uri` is published before its node is pruned

#### Scenario: An orphan publishes nothing

- **WHEN** `admin.reconcile` finds a `.md` that matches no `file_pattern`
- **THEN** it is reported under `orphan`
- **AND** no `ChangeEvent` is published for it

### Requirement: Reconcile fires triggers when run in-process under serve

The system SHALL make `reconcile` invocable on the serve surface (not CLI-only) so a running server can reconcile on demand in the serve process, where the trigger dispatcher is subscribed to the change bus. Divergence events from an in-process reconcile SHALL reach the dispatcher and fire trigger-matching jobs through the loopback spawner. A standalone one-shot CLI reconcile (no serve process, no dispatcher) SHALL publish to a bus with no firing subscriber and therefore fire no jobs.

#### Scenario: an out-of-band edit reconciled under serve fires its triggered job

- **WHEN** a tracked file is changed out-of-band and `reconcile` runs in-process while serve has the dispatcher subscribed
- **THEN** the matching `ChangeEvent` is published
- **AND** a job whose trigger matches it is fired through the loopback spawner

#### Scenario: a standalone CLI reconcile fires no jobs

- **WHEN** `admin reconcile` is run as a one-shot CLI with no serve process
- **THEN** divergences are re-indexed and reported but no job is dispatched

### Requirement: Activity records the originating surface

The system SHALL tag each recorded activity entry with the originating `surface` (e.g. `claude.ai`, `claude-code`, `cursor`, `cli`) derived from the transport/principal context, so the user can later see which surface drove a change. When the transport identifier is unavailable, `surface` SHALL be recorded as `unknown` rather than guessed.

#### Scenario: Surface tagged on a write

- **GIVEN** an `entity.update` invoked over the stdio MCP transport from claude-code
- **WHEN** the activity entry is written
- **THEN** its `surface` field reflects the originating surface (or `unknown` if the transport id is not exposed)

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

### Requirement: boot catch-up refreshes every derived model

At boot, before serving, the owner SHALL bring its derived models up to the vault with a full
reconcile through every derived model (the graph and, once built, search), so a file created,
edited or deleted while no server ran is reflected in search as well as in the graph. A search
index that has never been built SHALL be left to its first build. A graph that cannot be read
SHALL be set aside and fully re-indexed, as before.

#### Scenario: a file edited while no server ran is found by its new text

- **GIVEN** a vault whose search index holds a note's original wording
- **AND** the note's file is edited on disk while no server runs
- **WHEN** the owner boots
- **THEN** a lexical search finds the new wording and no longer finds the original

#### Scenario: a file deleted while no server ran leaves search

- **GIVEN** a vault whose search index holds a note
- **AND** the note's file is deleted while no server runs
- **WHEN** the owner boots
- **THEN** the note is in neither search nor the graph
