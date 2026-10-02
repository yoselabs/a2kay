## ADDED Requirements

### Requirement: A source without a URL is keyed by its bytes

A `source` MAY omit `url` when it carries an attachment and `provided_by` (`link[person|company]`). `source` declares `unique: [url]`: two sources SHALL NOT share a `url` (`duplicate_value`, blocking, naming the existing source). Two URL-less sources are not compared by their bytes in this change.

#### Scenario: A client-provided document
- **WHEN** a source is created with `provided_by: "[[company/76]]"` and a PDF attachment, no `url`
- **THEN** the write succeeds

#### Scenario: The same URL twice
- **GIVEN** a source with `url: https://example.com/a`
- **WHEN** a second source is created with the same `url`
- **THEN** the write is refused with reason `duplicate_value` naming the existing source

## REMOVED Requirements

### Requirement: Source declares a default evidence strength of corroborated
**Reason**: Strength moves to the shared five-step ladder (ontology-packs "Evidence-capable kinds share one strength ladder").
**Migration**: The conversion maps `corroborated` → `reported`, `documented` → `documented`, `asserted` → `asserted`.
