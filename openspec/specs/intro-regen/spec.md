# intro-regen Specification

## Purpose
a2kay ships a bundled `intro_regen` job — the producer of the discovery `memory`-section overlay `.a2kay/context.distilled.md`. It distills a short "active context" brief from a sample of recent activity via the LLM and writes it through the fixed-path context-overlay write. It writes only the un-indexed overlay (never an entity), runs on a `schedule` with no change-event triggers (a periodic digest, not a per-edit reaction), and is shipped into a fresh vault's jobs pack (inert until the vault is trusted).

## Requirements

### Requirement: the intro-regen job distills the active-context overlay from recent activity

The system SHALL provide a bundled job `intro-regen` that distills a short "active context" brief from recent activity (recently-touched / sampled entities and any cheap active-focus signal available on the job ctx) via the LLM, and writes it to the discovery memory overlay `.a2kay/context.distilled.md` using the context-overlay write. The job SHALL declare `needs: ["llm"]`. When there is no activity to summarize, the job SHALL be a clean no-op (not an error).

#### Scenario: the job distills recent activity into the overlay

- **GIVEN** a vault with recent entity activity and an LLM provider configured
- **WHEN** the `intro-regen` job runs
- **THEN** it calls the LLM with the gathered activity
- **AND** writes the returned brief to `.a2kay/context.distilled.md`

#### Scenario: an empty vault is a clean no-op

- **GIVEN** a vault with no activity to summarize
- **WHEN** the `intro-regen` job runs
- **THEN** it completes successfully without writing a non-empty overlay
- **AND** reports that it distilled nothing

### Requirement: the intro-regen job never mutates real entities

The intro-regen job SHALL write ONLY the un-indexed context overlay and SHALL NOT create, update, move, or delete any entity. Its output therefore never enters the graph or the trigger bus.

#### Scenario: the job touches no entity

- **WHEN** the `intro-regen` job runs to completion
- **THEN** no entity is created, updated, moved, or deleted
- **AND** the only file written is `.a2kay/context.distilled.md`

### Requirement: the intro-regen job runs on a schedule with no trigger

The intro-regen job SHALL run on a recurring `schedule` and SHALL NOT declare any change-event `triggers`. The memory overlay is a periodic digest of recent activity, not a reaction to a single entity edit, so it is not wired to the change bus.

#### Scenario: the job declares a schedule and no triggers

- **WHEN** the `intro-regen` job metadata is inspected
- **THEN** it declares a `schedule`
- **AND** it declares no `triggers`

### Requirement: the intro-regen job is bundled in the bootstrap pack

The system SHALL install `intro-regen` into a vault's `.a2kay/jobs/` as part of the bootstrap pack, so a fresh vault has the job available. The install SHALL be idempotent.

#### Scenario: bootstrap installs the intro-regen job

- **WHEN** the bootstrap pack is installed into a fresh vault
- **THEN** the `intro-regen` job file is present in `.a2kay/jobs/`
- **AND** re-running the install does not duplicate it
