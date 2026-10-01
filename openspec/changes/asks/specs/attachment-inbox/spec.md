## REMOVED Requirements

### Requirement: Unlinked inbox files are surfaced for triage

**Reason**: triage goes through asks; `intro` shows open asks and tool results announce new ones.
**Migration**: an adopted file creates an ask ("what is this?") with the file in `about`; answering
it classifies the file.

## ADDED Requirements

### Requirement: An adopted file asks the owner what it is

When the sweep adopts a file, the system SHALL create an ask about the new `dropped_file` with the
question what it is, and SHALL apply the answer (link it to an entity, or keep it unlinked) and
delete the ask.

#### Scenario: A dropped scan asks to be classified

- **GIVEN** a scan dropped into the drop directory
- **WHEN** the sweep adopts it
- **THEN** an open ask about the new dropped file exists
