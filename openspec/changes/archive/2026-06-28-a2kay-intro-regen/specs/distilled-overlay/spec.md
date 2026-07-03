## ADDED Requirements

### Requirement: a fixed-path context overlay write produces the discovery memory overlay through the core

The system SHALL provide a context-overlay write, distinct from the entity-anchored `write_distilled`, that writes the discovery memory overlay at the fixed path `.a2kay/context.distilled.md` (`layout.context_distilled_path`). Unlike `write_distilled`, it SHALL NOT require or resolve an anchor entity (the context overlay belongs to no entity). It SHALL be a single-writer write (serialized through the shared write guard) and SHALL be audited.

#### Scenario: a context-overlay write lands at the fixed path

- **WHEN** the context-overlay write is called with a body
- **THEN** `.a2kay/context.distilled.md` is written with that body
- **AND** no anchor entity is required for the write to succeed

#### Scenario: the context-overlay write serializes through the shared guard

- **WHEN** a context-overlay write runs
- **THEN** it holds the same single-writer guard as entity writes for its critical section

### Requirement: the context overlay write is un-indexed and emits no change event

The system SHALL NOT index the context overlay into the graph or search (it is a `*.distilled.md` overlay, indexer-skipped) and SHALL NOT publish a `ChangeEvent` for a context-overlay write. The write therefore never reaches the trigger bus, so it cannot fire any job.

#### Scenario: a context-overlay write creates no graph node

- **WHEN** the context overlay is written
- **THEN** the graph contains no node for `.a2kay/context.distilled.md`

#### Scenario: a context-overlay write publishes nothing

- **WHEN** a context-overlay write succeeds and a subscriber is attached to the change bus
- **THEN** the subscriber is not invoked for the write

### Requirement: the context overlay write is reachable from the job ctx

The system SHALL expose the context-overlay write on the job context as `ctx.write_context_overlay(body, frontmatter?)` in both the direct context (standalone `admin run_job`) and the loopback context (under `serve`). Under loopback the call SHALL funnel through the internal spoke to the core, so the job subprocess writes no vault file directly.

#### Scenario: a job writes the context overlay through the loopback ctx

- **WHEN** a job running under serve calls `ctx.write_context_overlay(body="...")`
- **THEN** the overlay is written by the core (the parent process), not by the job subprocess
