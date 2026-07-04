## MODIFIED Requirements

### Requirement: Convert preserves identity across kind change

The system SHALL, on `entity.convert(kind, id, new_kind)`, move the entity to the new kind's `file_pattern`, validate frontmatter against the new schema (warn-class), preserve the entity id, and emit an audit entry. Conversions are only allowed for `(kind, new_kind)` pairs declared in the source kind's `allowed_conversions` list (in the schema). When the conversion crosses shape from `container` to `leaf`, the system SHALL first synchronously reindex and verify the source has **zero children** in the graph; if any child exists the conversion MUST fail with reason `downgrade_not_childless` (listing the blocking child ids) and MUST NOT relocate the file. This childless guard has no `force` bypass. Because identity is the path id (folder-primary, ADR 0032) and links are id-anchored, a preserved id means no inbound link is rewritten.

#### Scenario: Promote raw_signal to scoping_doc

- **GIVEN** raw_signal kind declares `allowed_conversions=["scoping_doc"]`
- **AND** entity `(kind="raw_signal", id="r1")` exists
- **WHEN** `entity.convert(kind="raw_signal", id="r1", new_kind="scoping_doc")` is called
- **THEN** the file moves to the scoping_doc file_pattern
- **AND** the file's frontmatter `kind` field becomes `scoping_doc`

#### Scenario: Disallowed conversion rejected

- **GIVEN** raw_signal kind declares `allowed_conversions=["scoping_doc"]` (does not include `project`)
- **WHEN** `entity.convert(kind="raw_signal", id="r1", new_kind="project")` is called
- **THEN** the call fails with reason `conversion_not_allowed`

#### Scenario: Container-to-leaf downgrade blocked while children exist

- **GIVEN** a container kind entity that has at least one child in the graph
- **AND** the source kind declares an `allowed_conversions` entry to a `leaf` kind
- **WHEN** `entity.convert` to that leaf kind is called
- **THEN** the call fails with reason `downgrade_not_childless`
- **AND** the source file is not relocated

#### Scenario: Container-to-leaf downgrade allowed when childless

- **GIVEN** a container kind entity with no children in the graph
- **AND** the source kind declares an `allowed_conversions` entry to a `leaf` kind
- **WHEN** `entity.convert` to that leaf kind is called
- **THEN** the entity relocates to the leaf `file_pattern` with its id preserved
