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

### Requirement: A claim proposal is an ask with three answers

The job SHALL create one ask per proposed `(claim, document)` pair: the question names the document and the claim, `about` links both, the body gives the reason it matched, `options` are `supports`, `contradicts` and `unrelated`, and `payload` holds the claim and the document. On a later run it SHALL append the document to the claim's `evidence` for `supports`, `counter_evidence` for `contradicts` and `rejected_evidence` for `unrelated`, then delete the ask. It SHALL NOT ask about a pair already in any of the three fields or already asked, and SHALL keep at most 25 of its asks open at once.

#### Scenario: Supports backs the claim
- **GIVEN** an ask proposing artifact "offer" for the claim "Robin works at Acme"
- **WHEN** the owner answers `supports` and the job runs
- **THEN** the claim's `evidence` holds the artifact and the ask is gone

#### Scenario: Unrelated is remembered
- **WHEN** the owner answers `unrelated` and the job runs, then the document changes again
- **THEN** the claim's `rejected_evidence` holds the artifact and no new ask is created for the pair

## REMOVED Requirements

### Requirement: Only statements with no resolved evidence are candidates
**Reason**: `statement` is removed; claims carry evidence.
**Migration**: The job reads claims; see "Only claims with no evidence are candidates".

### Requirement: A proposal is an ask the owner answers
**Reason**: The answers now land on a claim, and there are three of them.
**Migration**: See "A claim proposal is an ask with three answers".
