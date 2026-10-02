## ADDED Requirements

### Requirement: A signal is a dated, attributed observation

`signal` SHALL declare `title` (required), `date` (required), `nature` (enum `experience | ask | assertion | announcement | measurement`), `value` and `unit` (optional), `evidence` (`list[link[source|call|artifact]]`), `attributed_to` (`link[person|company]`), `about` (`list[link[any]]`), `strength`, `status` (enum `live | superseded | withdrawn`, default `live`) and `superseded_by` (`link[signal]`). A signal has no expiry.

#### Scenario: A fact about a company
- **WHEN** a signal "Dunder Paper ARR $4.2M" is created with `date: 2025-09-01`, `value: 4200000`, `unit: USD`, `about: ["[[company/12]]"]`
- **THEN** company 12 lists the signal among its backlinks

#### Scenario: A signal needs a date
- **WHEN** a signal is created without `date`
- **THEN** the write is refused with reason `required_field`

## REMOVED Requirements

### Requirement: Signal fields and statement support
**Reason**: `statement` is removed; the observation is the signal itself.
**Migration**: See "A signal is a dated, attributed observation".
