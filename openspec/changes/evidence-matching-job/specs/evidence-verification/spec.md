## REMOVED Requirements

### Requirement: Proposals carry a reason and survive reindex

**Reason**: a proposal is an ask, a file in the vault; reindex does not touch it.
**Migration**: replaced by "A proposal is an ask the owner answers".

### Requirement: Pending proposals are surfaced for triage

**Reason**: `intro` shows open asks and tool results announce new ones (`asks`).
**Migration**: none; the `verification` section and `pending_evidence` finding are removed.

### Requirement: Matching runs on evidence arrival with an interval backstop

**Reason**: matching is a kernel-pack job.
**Migration**: replaced by "Matching is a kernel-pack job".

## ADDED Requirements

### Requirement: Matching is a kernel-pack job

The kernel pack SHALL ship a job `match-evidence`, triggered by the create and update of kinds that
carry `strength` or attachments and run on a schedule, which matches as "Matching is graph-local
first, then search-widened" describes. The engine SHALL NOT name `statement`, `evidence` or
`strength`. The job runs only in a trusted vault.

#### Scenario: A filed contract is matched by the job

- **GIVEN** a trusted vault with an open statement on project/7 and a new artifact inside project/7
- **WHEN** the artifact is created
- **THEN** the job creates an ask about the artifact and the statement

### Requirement: A proposal is an ask the owner answers

The job SHALL create one ask per proposed `(statement, document)` pair with the claim, the document,
the reason it matched, and options `accept` and `reject`. On `accept` it SHALL append the document to
the statement's `evidence`; on `reject` to its `rejected_evidence`; then it SHALL delete the ask. It
SHALL NOT ask about a pair already in either list or already asked.

#### Scenario: Accepting backs the claim

- **GIVEN** an ask proposing source/12 for "Robin works at Acme"
- **WHEN** the owner answers `accept` and the job runs
- **THEN** the statement's `evidence` holds source/12 and the ask is gone

#### Scenario: Rejecting is remembered in the vault

- **WHEN** the owner answers `reject` and the job runs
- **THEN** the statement's `rejected_evidence` holds source/12, the ask is gone, and the pair is not asked again
