# option-kind Specification

## Purpose
The `option` kind: something we could build or do, justified or undermined by claims, and settled by a decision — so candidates are kept apart from the needs they answer and the choices made about them.

## Requirements

### Requirement: An option links to the claims behind it

The kernel pack SHALL ship an `option` kind nested under a project or research, with fields `title` (required), `status` (enum `proposed | designed | built | refused | parked`, default `proposed`), `supported_by` and `undermined_by` (each `list[link[claim]]`), `depends_on` (`list[link[option]]`), `refused_because` (string), `revisit_trigger` (string) and `built_in` (string).

#### Scenario: An option undermined by a finding
- **WHEN** an option is created with `undermined_by: ["[[claim/42]]"]`
- **THEN** the write succeeds and `claim/42`'s backlinks list the option

#### Scenario: Supported by something other than a claim is refused
- **WHEN** an option is created with `supported_by: ["[[signal/x]]"]`
- **THEN** the write is refused with reason `link_target`

### Requirement: A refused option says when to look again

An option whose `status` is `refused` SHALL carry `revisit_trigger`.

#### Scenario: Refused without a trigger
- **WHEN** an option is updated to `status: refused` with no `revisit_trigger`
- **THEN** the write is refused with reason `required_field` naming `revisit_trigger`
