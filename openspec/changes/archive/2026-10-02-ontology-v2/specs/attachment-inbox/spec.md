## ADDED Requirements

### Requirement: A dropped file is quarantined as a capture

A file adopted from the drop folder SHALL become a `capture` with `subtype: file`, `source: drop` and `status: new`, placed by that kind's pattern, carrying the file as its attachment. An answered adopt ask that names an entity SHALL set `absorbed_into` to it and `status` to `absorbed`. The surfaces that report untriaged drops SHALL report nothing when `capture` is not registered.

#### Scenario: Adoption lands in the inbox
- **GIVEN** a settled `report.pdf` in the drop folder
- **WHEN** the adopt sweep runs
- **THEN** a capture under `Inbox/` with `status: new` carries `report.pdf`, and an ask about it exists

#### Scenario: The answer absorbs the capture
- **GIVEN** that ask answered with `[[project/7]]`
- **WHEN** the sweep runs again
- **THEN** the capture has `status: absorbed` and `absorbed_into: [[project/7]]`, and the ask is gone

## REMOVED Requirements

### Requirement: A dropped file is quarantined as a dropped_file
**Reason**: `dropped_file` becomes `capture` (ontology-v2 D8).
**Migration**: The conversion maps `unlinked` → `new` and `linked` → `absorbed` with `absorbed_into` from `belongs_to`.

### Requirement: An adopted file asks the owner what it is
**Reason**: Restated for `capture` in "A dropped file is quarantined as a capture".
**Migration**: Same ask flow; the answer sets `absorbed_into`.
