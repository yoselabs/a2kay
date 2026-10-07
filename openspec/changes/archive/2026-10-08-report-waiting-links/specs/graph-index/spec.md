## ADDED Requirements

### Requirement: Waiting link fields are reported

`validate_vault` SHALL report each link-field value that names no entity yet as a schema finding
with check `waiting_link`, severity `warn`, naming the entity, the field and the text, and SHALL
count them in `summary.waiting_link`. They SHALL NOT be counted as broken refs.

#### Scenario: A claim's evidence names a signal that does not exist
- **GIVEN** a claim whose `evidence` holds "Some missing signal", which names no entity
- **WHEN** `validate_vault` runs
- **THEN** one `waiting_link` finding names the claim, `evidence` and "Some missing signal"
