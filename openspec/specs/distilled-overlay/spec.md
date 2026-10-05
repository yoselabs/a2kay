# distilled-overlay Specification

## Purpose
a2kay writes an entity's `*.distilled.md` overlay sibling through the single-writer core. The overlay is a regen target (ADR 0016 layer 2), not an entity: it is anchored on an existing entity and written at that file's stem plus `.distilled.md`, so it can only ever append the suffix and never clobber the kernel. The write is audited but deliberately un-indexed (overlays are indexer-skipped) and event-free (it never reaches the trigger bus, so a regen job cannot re-fire on its own output). The primitive is reusable for context/intro overlays; the profile regen job is its first caller.

## Requirements

### Requirement: an overlay write produces an entity's distilled sibling through the core

The system SHALL provide a `write_distilled(type, id, body, frontmatter?)` verb that
writes the `*.distilled.md` overlay sibling of an existing entity through the
single-writer core. It SHALL resolve the entity's own file path and write the
overlay at that path's stem plus `.distilled.md` (e.g. `me.md` → `me.distilled.md`),
so it can only ever append the suffix and never overwrite the entity's own file.
The write SHALL be atomic and SHALL be audited.

#### Scenario: writing the profile overlay creates the distilled sibling

- **WHEN** `write_distilled(type="profile", id="me", body="...")` is called and `Profile/me.md` exists
- **THEN** `Profile/me.distilled.md` is written with that body
- **AND** `Profile/me.md` (the kernel) is unchanged

#### Scenario: the overlay write is audited

- **WHEN** an overlay write succeeds
- **THEN** an audit entry records the write

### Requirement: the overlay write refuses a non-existent anchor entity

The system SHALL require the anchoring entity to exist before writing its overlay.
When `write_distilled` targets a `(type, id)` that does not resolve to an existing
entity, the call SHALL fail with a typed `not_found` error and write nothing.

#### Scenario: overlay write on a missing entity fails

- **WHEN** `write_distilled(type="profile", id="nope", body="...")` is called and no such entity exists
- **THEN** the call fails with reason `not_found`
- **AND** no overlay file is written

### Requirement: the overlay write is un-indexed and emits no change event

The system SHALL NOT index a distilled overlay into the graph or search (overlays
are indexer-skipped) and SHALL NOT publish a `ChangeEvent` for an overlay write.
A distilled write therefore never reaches the trigger bus, so a regen job triggered
by an entity mutation cannot be re-fired by its own overlay output.

#### Scenario: an overlay write creates no graph node

- **WHEN** an overlay is written for an entity
- **THEN** the graph contains no node for the overlay file

#### Scenario: an overlay write publishes nothing

- **WHEN** an overlay write succeeds and a subscriber is attached to the change bus
- **THEN** the subscriber is not invoked for the overlay write

### Requirement: the overlay write is reachable from the job ctx

The system SHALL expose the overlay write on the job context as
`ctx.write_distilled(type, id, body, frontmatter?)` in both the direct context
(standalone `admin run_job`) and the loopback context (under `serve`). Under
loopback the call SHALL funnel through the internal spoke to the core, so the job
subprocess writes no vault file directly.

#### Scenario: a job writes its overlay through the loopback ctx

- **WHEN** a job running under serve calls `ctx.write_distilled(type="profile", id="me", body="...")`
- **THEN** the overlay is written by the core (the parent process), not by the job subprocess
