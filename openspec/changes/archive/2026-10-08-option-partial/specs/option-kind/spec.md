## MODIFIED Requirements

### Requirement: An option links to its evidence

The kernel pack SHALL ship an `option` kind nested under a project or research, with fields `title` (required), `status` (enum `proposed | designed | partial | built | refused | parked`, default `proposed`; `partial` — built in part — is live, `built` is done), `evidence` and `counter_evidence` (each `list[link[claim]]`: the claims it rests on and the ones against it), `depends_on` (`list[link[option]]`), `refused_because` (string), `revisit_trigger` (string) and `built_in` (string). An option SHALL NOT declare `supported_by` or `undermined_by`.

#### Scenario: An option with counter-evidence
- **WHEN** an option is created with `counter_evidence: ["[[claim/42]]"]`
- **THEN** the write succeeds and `claim/42`'s backlinks list the option

#### Scenario: Evidence other than a claim is refused
- **WHEN** an option is created with `evidence: ["[[signal/x]]"]`
- **THEN** the write is refused with reason `link_target`

#### Scenario: The old names are refused
- **WHEN** an option is created with `supported_by: ["[[claim/42]]"]`
- **THEN** the write is refused with reason `undeclared_field`

#### Scenario: A half-built option is live
- **WHEN** an option has `status: partial`
- **THEN** `find(type="option", where={"status": "@live"})` lists it
