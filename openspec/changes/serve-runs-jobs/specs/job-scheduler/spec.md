## ADDED Requirements

### Requirement: the default served deployment runs the job runtime, gated by trust

The shipped serve deployment SHALL enable the internal spoke by default, so the
on-serve scheduler runs out of the box — both time-due jobs and event-triggered
(reactive) jobs fire without extra operator action. Job **execution** SHALL remain
gated by vault trust independently of the spoke: when the vault is not trusted, the
scheduler SHALL still run but every dispatched job SHALL be refused before spawning
(`resolve_trusted_record` → `TrustRequiredError`), so no job code executes and
serve stays up. The a2kay-registered on-serve service (the one the shipped `serve`
invokes) SHALL be what drives this — not a test-only stand-in.

#### Scenario: a reactive job fires through the real on-serve service over a trusted vault

- **GIVEN** a trusted vault with a job declaring `triggers: ["project.created"]`
- **AND** the real registered on-serve service is running with a serve context whose `internal_uds` is bound to the spoke
- **WHEN** `entity.create(type="project", …)` commits and publishes its `ChangeEvent`
- **THEN** the service's scheduler matches the trigger and fires the job through the loopback spoke
- **AND** the job's write lands in the single-writer core

#### Scenario: an untrusted vault runs the scheduler but executes nothing

- **GIVEN** an untrusted vault with the same job and a bound spoke
- **WHEN** a matching `ChangeEvent` is published
- **THEN** the scheduler dispatches the job but the spawn is refused with `TrustRequiredError` before any subprocess runs
- **AND** no job write occurs and the serve process stays up
