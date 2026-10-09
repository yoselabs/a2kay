## MODIFIED Requirements

### Requirement: Every error carries a code from one catalogue

Every typed error the system raises SHALL carry a `code`: a snake_case string drawn from one
catalogue that lists, per code, when it fires, the fields of its `details`, and whether it is
retryable. The code SHALL be a property of the error's class, declared where the class is
defined; a class without one SHALL fail at definition, not at the first raise. Two classes
SHALL NOT share a code. The machine-readable `reason` string in `details` SHALL NOT exist on
any error: an agent or job branches on `code` alone.

The consumer catalogue (codes an agent can receive from an entity verb) is: `not_found`,
`unknown_type`, `ambiguous_ref`, `link_target_kind`, `version_conflict`, `id_exists`,
`child_type_not_permitted`, `cardinality_exceeded`, `referenced_required`,
`validation_failed`, `entity_unreadable`, `double_escaped_body`, `id_required`,
`server_owned_key`, `attachment_too_large`, `attachment_name_collision`,
`attachment_binary_as_text`, `secret_file_name`, `lfs_missing`, `no_attachment`,
`ambiguous_attachment`, `invalid_filter`, `bad_order`, `cursor_mismatch`,
`unknown_section`, `duplicate_value`, `vault_locked`, `invalid_argument`, `internal_error`,
`private_withheld`, `restricted`, `consent_declined`, `consent_unavailable` and
`sensitivity_lower`. Operator verbs (CLI, ontology, jobs) MAY raise further catalogue codes.

#### Scenario: An id collision is told by its code

- **GIVEN** a person `robin-vale` exists
- **WHEN** an agent creates another person with id `robin-vale`
- **THEN** the error's `code` is `id_exists`
- **AND** its `details` carry the existing entity's reference and no `reason` key

#### Scenario: A typed error without a code cannot be defined

- **WHEN** a new typed error class is declared without a `code`
- **THEN** the declaration itself fails, naming the class

#### Scenario: The catalogue has no duplicates

- **WHEN** every typed error class is enumerated
- **THEN** each has a code listed in the catalogue and no two classes share one
