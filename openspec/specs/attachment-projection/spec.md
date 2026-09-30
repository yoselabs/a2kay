# attachment-projection Specification

## Purpose
A kind may declare that one of its attachments projects into the entity's own body: the converted text lands in a managed region of the markdown, so the entity reads as one document instead of a stub pointing at a file. Projection state is files-canonical and queryable as a work queue — creating a projecting entity with a source attachment marks it pending, the job runtime fills the region, and a failure records status without losing the entity. A read enricher surfaces the state so a caller never has to guess whether the body is complete.

## Requirements

### Requirement: A kind may declare an optional projection

The system SHALL let an `EntityType` declare an optional `projection`, meaning entities of that kind derive their body from a raw attachment via the opinionated converter. A kind without a `projection` declaration behaves exactly as before (no projection). The declaration SHALL round-trip through the ontology YAML and be accepted by the meta-schema. The `projection` names the attachment role that feeds the body (default `source`); the converter itself is chosen by the attachment's format, not declared.

#### Scenario: A projecting kind round-trips its declaration

- **GIVEN** the `artifact` kind declares a `projection`
- **WHEN** the ontology is loaded from YAML
- **THEN** the loaded `EntityType` for `artifact` carries the projection declaration
- **AND** a kind with no `projection` declaration loads with none

### Requirement: Projection status is files-canonical and queryable as a queue

The system SHALL record an entity's projection status in frontmatter as `projection_status ∈ {pending, done, failed}` and project it into a `projection_status` node column so the graph index serves as the projection queue. `projection_status` SHALL be an allowed `graph.query` filter field, so `pending` entities are enumerable. Only the transitions `pending → done` and `pending → failed` are persisted (never a per-tick write). An entity crashed mid-projection remains `pending` and is thus re-discoverable.

#### Scenario: Pending entities are queryable as the queue

- **GIVEN** an `artifact` entity marked `projection_status: pending`
- **WHEN** `graph.query(where={projection_status: "pending"})` runs
- **THEN** the entity is returned
- **AND** after projection completes the same query no longer returns it

### Requirement: Creating a projecting entity with a source attachment marks it pending

The system SHALL, when a `create` or `update` stores a new source attachment on an entity whose kind declares `projection`, set that entity's `projection_status` to `pending` in the same write. Projection SHALL NOT run inline on the write path. An update to a projecting entity that does not add a new source attachment SHALL NOT re-mark it pending.

#### Scenario: create(file=) on a projecting kind marks pending, no inline conversion

- **WHEN** `entity.create(type="artifact", file=<deck bytes>, attachment_name="deck.html")` is called
- **THEN** the entity is created with `projection_status: pending`
- **AND** no conversion runs during the create call

### Requirement: Projection runs in the sandboxed job runtime and fills a managed body region

The system SHALL run projection as a first-party job in the existing sandbox (trust-gated subprocess, timeout, resource limits), never in the request path. The job SHALL read the entity's source attachment, invoke the opinionated converter, and write the converted markdown into a machine-exclusive managed body region delimited by explicit sentinels, then set `projection_status` to `done` (or `failed`). The job SHALL replace the entire managed region on each run (idempotent) and SHALL preserve body content outside the region. A projecting entity left `pending` (e.g. after a crash) SHALL be re-projected by a scheduled backstop.

#### Scenario: Projection fills the managed region and completes

- **GIVEN** an `artifact` entity marked `pending` with a source `deck.html` attachment
- **WHEN** the projection job runs
- **THEN** the entity body's managed region contains the converted markdown
- **AND** `projection_status` becomes `done`

#### Scenario: Re-projection is idempotent and preserves human prose

- **GIVEN** a projected entity whose body has human notes outside the managed region
- **WHEN** projection runs again
- **THEN** the managed region is replaced with the fresh conversion
- **AND** the human notes outside the region are unchanged

#### Scenario: A stuck-pending entity is re-projected by the backstop

- **GIVEN** an entity that remained `projection_status: pending` (job never completed)
- **WHEN** the scheduled backstop runs
- **THEN** the entity is projected and its status advances

### Requirement: Failed projection records status without losing the entity

The system SHALL, when the converter returns `failed` (or projection otherwise cannot complete), set `projection_status: failed`, record the fidelity/warnings, and leave the entity present and searchable. A non-high fidelity result SHALL prepend the Obsidian `> [!warning]` fidelity callout at the head of the managed body region.

#### Scenario: A failed conversion marks failed and keeps the entity

- **GIVEN** a source attachment the converter cannot parse
- **WHEN** the projection job runs
- **THEN** `projection_status` becomes `failed` with the failure reason recorded
- **AND** the entity is still returned by `entity.list(type="artifact")`

### Requirement: Projection status is surfaced on read via an enricher

The system SHALL surface projection status on `entity.read` through the read-enricher pipeline: a projection-status enricher keyed on `projection_status` contributes `meta["projection"]` (at least the status, plus engine/fidelity when recorded). It is registered as the second enricher on the pipeline and is read-only.

#### Scenario: Reading a projecting entity reports projection status in meta

- **GIVEN** an `artifact` entity with `projection_status: done`
- **WHEN** `entity.read(type="artifact", id=...)` is called
- **THEN** `meta["projection"]` reports status `done`

### Requirement: Projection reads only source bytes that match the manifest

The system SHALL, before converting a source attachment whose manifest entry records a
`sha256`, check the bytes against it. On a mismatch — including an LFS pointer file standing
in for bytes that were never fetched — the projection SHALL set `projection_status: failed`
with reason `attachment_unverified` and SHALL NOT write the managed region. An entry without a
`sha256` SHALL be projected as before.

#### Scenario: A pointer file is not projected

- **GIVEN** an `artifact` entity marked `pending` whose source file on disk is an LFS pointer
- **WHEN** the projection job runs
- **THEN** `projection_status` becomes `failed` with reason `attachment_unverified`
- **AND** the body's managed region is unchanged

#### Scenario: Matching bytes are projected

- **GIVEN** a pending `artifact` whose source bytes match the recorded `sha256`
- **WHEN** the projection job runs
- **THEN** `projection_status` becomes `done`
