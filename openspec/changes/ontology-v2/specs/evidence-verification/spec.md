## ADDED Requirements

### Requirement: Only claims with no evidence are candidates

The evidence-matching job SHALL consider a `claim` a candidate when its `status` is `open` or `contested` and its `evidence` holds no entity of strength `documented` or above. It SHALL propose matches for `evidence` and, separately, for `counter_evidence`.

#### Scenario: An open claim with only a felt signal
- **GIVEN** an open claim whose only evidence is a signal of strength `felt`
- **WHEN** the job runs
- **THEN** the claim is a candidate

#### Scenario: A supported claim with a documented source
- **GIVEN** a supported claim whose evidence includes a `documented` source
- **WHEN** the job runs
- **THEN** the claim is not a candidate

## REMOVED Requirements

### Requirement: Only statements with no resolved evidence are candidates
**Reason**: `statement` is removed; claims carry evidence.
**Migration**: The job reads claims; see "Only claims with no evidence are candidates".
