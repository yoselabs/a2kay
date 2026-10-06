# self-correcting-errors Specification

## Purpose
Errors are written so the agent that caused them can fix them without a round trip: a wrong-input error carries its valid set, and a type-not-registered condition raises the one canonical typed error through a single path rather than a different message per call site.

## Requirements

### Requirement: wrong-input errors carry their valid set

When a verb rejects an input because it names something outside a known set, the raised typed error SHALL carry that valid set in `details` so the agent can correct without a second exploratory round-trip. Each such error SHALL carry its catalogue `code`. Specifically: an unknown entity type SHALL fail `unknown_type` with the sorted registered types; a `find` filter the ontology rules out SHALL fail `invalid_filter` with one finding per problem, each carrying the valid set (`allowed`) where one exists — for an unknown field, the sorted filterable fields; an unknown `find` order SHALL fail `bad_order` with the sortable names; an unknown `read` section SHALL fail `unknown_section` with valid section ids; an unknown `intro` section, `find` facet or `attachment` format SHALL fail `invalid_argument` with `details.argument` naming the parameter and `details.allowed`.

#### Scenario: unknown type lists the registered types

- **WHEN** a verb is called with a `type` that is not registered in the ontology
- **THEN** it fails with `code == "unknown_type"`, `details.type` naming the given type and `details.registered` listing the registered type names

#### Scenario: unknown filter field lists the allowed fields

- **WHEN** `find` is called with a `where` key outside the allowed set
- **THEN** it fails with `code == "invalid_filter"` and a finding with `check` `undeclared_field` whose `allowed` lists the permitted fields

#### Scenario: an unknown order or section is told by its code

- **WHEN** `find` is called with `order="-priority"`, or `read` with a `section` the body lacks
- **THEN** the first fails with `code == "bad_order"` and `details.allowed` including `when`
- **AND** the second fails with `code == "unknown_section"` and `details.allowed` listing section ids

#### Scenario: unknown download format lists the allowed formats

- **WHEN** `attachment` is called with a `format` other than `bytes` or `link`
- **THEN** it fails with `code == "invalid_argument"`, `details.argument == "format"` and `details.allowed == ["bytes", "link"]`

### Requirement: type-not-registered raises the canonical typed error through one path

The system SHALL fail with `unknown_type` (not `not_found`) for every "type not registered" rejection, via a single shared helper, so the message and details are uniform across call sites. Entity-not-found (a registered type but no such id) SHALL remain `not_found`. Both retain effect category `input` so surface exit codes are unchanged.

#### Scenario: a bad type and a missing entity raise different, correct errors

- **WHEN** a verb is called with an unregistered `type`
- **THEN** it fails with `unknown_type` (with the registered set)
- **AND** when called with a registered `type` but a nonexistent `id`, it fails with `not_found`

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
`attachment_binary_as_text`, `lfs_missing`, `no_attachment`,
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

### Requirement: The error envelope is code, message, hint, retryable and details

An error SHALL reach a caller as the envelope `{code, message, hint, retryable, details,
envelope_version}` with `envelope_version` equal to `"2"`. `message` is the human-readable
sentence; `hint` says what to do next, or is null; `retryable` is true only when the same
call can succeed unchanged or after a re-read; `details` carries exactly the fields the
catalogue lists for that code. The envelope SHALL NOT carry the implementing class name, the
effect kind, or the chained cause; the effect kind still decides the CLI exit code and HTTP
status.

#### Scenario: The envelope has the v2 keys and no others

- **WHEN** any typed error is rendered for the wire
- **THEN** its keys are exactly `code`, `message`, `hint`, `retryable`, `details`, `envelope_version`
- **AND** `envelope_version` is `"2"`

#### Scenario: The exit code still follows the effect kind

- **WHEN** a CLI verb fails with `unknown_type`
- **THEN** it exits with the same code an `input` error exits with today

### Requirement: An unreadable entity file is a typed error

When the system cannot parse an entity's file — an unclosed frontmatter fence, frontmatter
that is not a mapping, or YAML the parser cannot read — any verb that needs that entity SHALL
fail with `entity_unreadable`, whose `details` carry the entity's `ref` and a one-line
`cause`. A parse failure SHALL NOT reach any caller as an untyped error. The file SHALL be
left as it is.

#### Scenario: A file with merge markers in its frontmatter

- **GIVEN** the file of company `acme` holds a conflict marker inside its frontmatter
- **WHEN** an agent reads or updates `company/acme`
- **THEN** the call fails with `entity_unreadable`, `details.ref` naming `company/acme` and `details.cause` naming the parse failure
- **AND** the file is unchanged

### Requirement: An untyped failure is internal_error

An exception that is not a typed error and reaches a verb's boundary SHALL be returned as
`internal_error`, not retryable, with `details.trace_id` linking it to the server log that
holds the original exception. The original exception's text SHALL NOT be sent to the caller.

#### Scenario: A bug inside a verb

- **GIVEN** a verb that raises a plain `KeyError`
- **WHEN** an agent calls it
- **THEN** the call returns `internal_error` with a `trace_id`
- **AND** the server log records the `KeyError` under that trace id

### Requirement: A job receives the typed error a verb raised

A verb called by a job through the spoke that fails SHALL raise, inside the job, the typed
error of the same code with the same `details`, so a job can branch on the error the same
way an in-process caller does.

#### Scenario: A job reads an entity that does not exist

- **GIVEN** a vault with no `profile/me`
- **WHEN** a job running through the spoke reads `profile/me` and catches the not-found error
- **THEN** its handler runs and the job completes

### Requirement: A write refused for its fields carries the kind's structure

When a write is refused for its fields — `validation_failed` with any finding whose check is
`undeclared_field`, `required_field`, `type_coerce`, `wrong_type`, `invalid_value`,
`invalid_status`, `link_format`, `link_target` or `link_not_found`, or `link_target_kind` — the
error's `details` SHALL also carry `kind`: the structure `intro(kind=<the written kind>)` returns
(discovery-handshake), so the agent corrects the write without another call. Other refusals SHALL
NOT carry it.

#### Scenario: an undeclared field comes back with the kind

- **WHEN** `create(type="capture", title="Call Robin", fields={"mood": "good"})` is refused because `capture` declares no `mood`
- **THEN** the error is `validation_failed` with an `undeclared_field` finding for `mood`
- **AND** `details.kind` lists `capture`'s fields, as `intro(kind="capture")` would

#### Scenario: a wrong type comes back with the kind

- **WHEN** `update(ref="capture/1", fields={"arrived_at": 12345})` is refused
- **THEN** the error is `validation_failed` with a `wrong_type` finding for `arrived_at`
- **AND** `details.kind` lists `capture`'s fields

#### Scenario: an id collision does not carry the kind

- **WHEN** a create fails `id_exists`
- **THEN** its `details` carry no `kind`
