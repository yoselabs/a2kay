## MODIFIED Requirements

### Requirement: Delete refuses if required-relation incoming

The system SHALL, on `entity.delete(type, id, version?, force?)`, check whether the entity still contains children — entities that link to it and whose kind is listed in its kind's `children:`. If any do, the call fails with reason `referenced_required` unless the caller passes `force=true`, which proceeds with deletion and surfaces all dangling references as warnings on next `graph.validate_vault`. When `version` is supplied it is enforced per the optimistic-concurrency capability before deletion.

#### Scenario: Delete blocked by required relation

- **GIVEN** a project P136 exists
- **AND** an ADR has frontmatter `project: P136` and is a child of P136 (its kind is listed in the project's `children:`)
- **WHEN** `entity.delete(type="project", id="P136")` is called without `force`
- **THEN** the call fails with reason `referenced_required` listing the ADR

#### Scenario: Force delete proceeds and dangles refs

- **WHEN** `entity.delete(type="project", id="P136", force=true)` is called in the same setup
- **THEN** the project file is removed
- **AND** the ADR's `project: P136` reference becomes a pending broken_ref
