## MODIFIED Requirements

### Requirement: A signal is a dated, attributed observation

`signal` SHALL declare `title` (required), `date` (required), `nature` (enum `experience | ask | assertion | announcement | measurement`), `value` and `unit` (optional), `attributed_to` (`link[person|company]`), `strength`, `status` (enum `live | superseded | withdrawn`, default `live`) and `superseded_by` (`link[signal]`). Where it came from is the base field `derived_from`, what it is about the base field `about`; a signal SHALL NOT declare its own `evidence`. A signal has no expiry.

#### Scenario: A fact about a company
- **WHEN** a signal "Dunder Paper ARR $4.2M" is created with `date: 2025-09-01`, `value: 4200000`, `unit: USD`, `about: ["[[company/12]]"]`
- **THEN** company 12 lists the signal among its backlinks

#### Scenario: A signal needs a date
- **WHEN** a signal is created without `date`
- **THEN** the write is refused with reason `required_field`

#### Scenario: A signal names the source it was said in
- **WHEN** a signal is created with `derived_from: ["[[source/9]]"]`
- **THEN** source 9 lists the signal among its backlinks with `edge_type` `derived_from`
- **AND** a signal created with `evidence` is refused with reason `undeclared_field`
