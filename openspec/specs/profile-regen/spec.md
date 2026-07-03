# profile-regen Specification

## Purpose
a2kay ships a bundled `profile_regen` job — the first real consumer of the folded trigger service (ADR 0024) and the producer of ADR 0016's emergent identity overlay. It regenerates `Profile/me.distilled.md` from the declared kernel plus the backlinks that project identity plus recent activity, distilled via the LLM and written through the overlay-write primitive. It never mutates the kernel, fires on both a `schedule` and the `profile.updated` trigger, and is shipped into a fresh vault's jobs pack (inert until the vault is trusted).

## Requirements

### Requirement: the profile-regen job distills the identity overlay from kernel, backlinks, and activity

The system SHALL ship a `profile_regen` job that regenerates `Profile/me.distilled.md`
from the declared kernel (`profile/me`), the backlinks projecting identity, and
recent activity, distilled via the LLM, and written through the overlay-write
primitive. The job SHALL declare `needs: ['llm']`. When no profile kernel exists
the job SHALL be a no-op rather than fail.

#### Scenario: regen replaces the stub overlay with a real distillation

- **WHEN** the `profile_regen` job runs against a vault whose `Profile/me.md` exists and `me.distilled.md` is the shipped stub
- **THEN** `Profile/me.distilled.md` is rewritten with the distilled narrative
- **AND** `intro`'s user section then reads `me.distilled.md` instead of the kernel

#### Scenario: no kernel is a no-op

- **WHEN** the job runs against a vault with no `Profile/me.md`
- **THEN** the job completes without error and writes no overlay

### Requirement: the regen job never mutates the kernel

The job SHALL NOT write or update `Profile/me.md`. It writes only the distilled
overlay. Kernel edits remain a human action (via the update verb) or a future
agent-proposed `profile.suggest()`, never a silent regen side effect.

#### Scenario: the kernel is untouched by a regen

- **WHEN** the `profile_regen` job runs and writes the overlay
- **THEN** `Profile/me.md` is byte-for-byte unchanged

### Requirement: the regen job fires on both a schedule and the profile-updated trigger

The job SHALL declare a `schedule` (periodic distillation of accreted activity) and
a `triggers: ["profile.updated"]` (prompt regen when the kernel is updated through
the write path). Sharing the folded dispatcher's single in-flight set, the job
SHALL NOT be run twice concurrently when a schedule tick and a trigger coincide.

#### Scenario: updating the kernel triggers a regen

- **WHEN** an `update` to `profile/me` commits while the trigger dispatcher is attached
- **THEN** the `profile_regen` job is fired through the loopback spawner

#### Scenario: a coincident schedule tick does not double-fire

- **WHEN** a schedule tick comes due while a trigger-fired regen of the same job is still in flight
- **THEN** the tick is suppressed and no second concurrent run is started

### Requirement: the regen job is bundled in the bootstrap pack

The system SHALL ship `profile_regen` in the bootstrap jobs pack so a freshly
installed vault contains it. The bundled job SHALL NOT run until the vault is
trusted for jobs (the trust gate is unchanged).

#### Scenario: a fresh vault contains the job but does not run it until trusted

- **WHEN** a vault is freshly bootstrapped and not yet trusted
- **THEN** `profile_regen` is present in the vault jobs directory
- **AND** it does not run until `trust_vault` is granted
