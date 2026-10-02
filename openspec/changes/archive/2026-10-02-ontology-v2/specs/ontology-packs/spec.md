## ADDED Requirements

### Requirement: Evidence-capable kinds share one strength ladder

`source`, `call`, `artifact` and `signal` SHALL accept a `strength` field with the ordered enum `felt < asserted < reported < documented < measured`. A kind MAY declare a default strength; an authored value overrides it.

#### Scenario: A measurement signal
- **WHEN** a signal is created with `nature: measurement` and `strength: measured`
- **THEN** the write succeeds and `strength` orders above `documented`

## REMOVED Requirements

### Requirement: Subject kinds support statements
**Reason**: `statement` is removed (ontology-v2 D3).
**Migration**: Facts about a subject are signals or claims with `about` pointing at it.
