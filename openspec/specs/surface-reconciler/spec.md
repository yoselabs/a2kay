# surface-reconciler Specification

## Purpose
TBD - created by archiving change a2kay-foundation. Update Purpose after archive.
## Requirements
### Requirement: Upload is dual-mode (inline bytes XOR local path)

The system SHALL accept attachments on `entity.upload` in exactly one of two mutually exclusive modes: `file` (inline bytes, the claude.ai / remote-MCP path) OR `path` (an absolute local filesystem path the server can read directly, the claude-code / CLI path). Supplying both or neither SHALL fail with a typed `input` error. Path mode SHALL copy the referenced file into the vault (never move or symlink the original).

#### Scenario: Inline bytes upload (remote surface)

- **WHEN** `entity.upload(parent_type="project", parent_id="136", file=<bytes>, filename="estimate.xlsx", attachment_role="source")` is called
- **THEN** the binary is stored under the parent's `raw/`
- **AND** the paired stub is created

#### Scenario: Local-path upload (local surface)

- **WHEN** `entity.upload(parent_type="project", parent_id="136", path="/Users/example-user/Downloads/estimate.xlsx", attachment_role="source")` is called
- **THEN** the file at that path is copied into the parent's `raw/`
- **AND** the original at `/Users/example-user/Downloads/` is left untouched

#### Scenario: Both modes supplied is rejected

- **WHEN** `entity.upload(..., file=<bytes>, path="/tmp/x.xlsx")` is called
- **THEN** the call fails with an `input` error reason `upload_mode_ambiguous`

### Requirement: next_id allocates the next free id for a type

The system SHALL expose `entity.next_id(type)` returning the next available id for that type given its `file_pattern` and the existing on-disk entities, so callers (and forms) can pre-allocate an id without racing. For numeric-id types (projects, ADRs) it returns the max existing numeric id + 1, zero-padded to the type's id width when the pattern declares one.

#### Scenario: Next project id

- **GIVEN** projects 134, 135, 136 exist
- **WHEN** `entity.next_id(type="project")` is called
- **THEN** it returns `137`

#### Scenario: Next zero-padded ADR id

- **GIVEN** the highest ADR id under a project is `0022` and the pattern declares width 4
- **WHEN** `entity.next_id(type="adr", parent_id="136")` is called
- **THEN** it returns `0023`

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

