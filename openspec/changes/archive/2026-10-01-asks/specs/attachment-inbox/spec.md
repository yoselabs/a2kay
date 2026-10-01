## REMOVED Requirements

### Requirement: Unlinked inbox files are surfaced for triage

**Reason**: triage goes through asks; `intro` shows open asks and tool results announce new ones.
**Migration**: an adopted file creates an ask ("What is <name>?") with the file in `about`;
answering it classifies the file.

## ADDED Requirements

### Requirement: An adopted file asks the owner what it is

When the sweep adopts a file, the system SHALL create an ask, `asked_by: adopt-inbox`, about the
new `dropped_file`. On a later sweep it SHALL apply each answered ask it created: an answer that is
a link to an entity sets the file's `belongs_to` to it and its `status` to `linked`; any other
answer leaves the file unlinked. It SHALL then delete the ask.

#### Scenario: A dropped scan asks to be classified

- **GIVEN** a scan dropped into the drop directory
- **WHEN** the sweep adopts it
- **THEN** an open ask about the new dropped file exists

#### Scenario: The answer links the file

- **GIVEN** that ask answered with `[[project/7]]`
- **WHEN** the sweep runs again
- **THEN** the dropped file has `status: linked` and `belongs_to: [[project/7]]`
- **AND** the ask is gone
