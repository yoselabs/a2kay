## REMOVED Requirements

### Requirement: Proposals carry a reason and survive reindex

**Reason**: a proposal is an ask, a file in the vault; reindex does not touch it, and its body
carries the reason.
**Migration**: replaced by "A proposal is an ask the owner answers".

### Requirement: A dismissed proposal is never re-proposed

**Reason**: dismissing is answering `reject`; the job records it on the statement.
**Migration**: replaced by "A proposal is an ask the owner answers".

### Requirement: Matching runs on evidence arrival with an interval backstop

**Reason**: matching is a kernel-pack job.
**Migration**: replaced by "Matching is a kernel-pack job".

### Requirement: Pending proposals are surfaced for triage

**Reason**: `intro` shows open asks and tool results announce new ones (`asks`).
**Migration**: none; the `verification` section and the `pending_evidence` finding are removed.

## MODIFIED Requirements

### Requirement: A proposal never attaches evidence or changes basis

The system SHALL record a match as an **ask** only. Matching SHALL NOT write the statement's
`evidence` list, at any score; only the owner's `accept` does. Silently treating a fuzzy match as
evidence is what asking exists to prevent.

#### Scenario: Matching leaves the vault untouched

- **GIVEN** an open statement and an arriving evidence entity that matches it
- **WHEN** matching runs
- **THEN** an ask is created
- **AND** the subject entity's `statements` frontmatter is unchanged

## ADDED Requirements

### Requirement: Matching is a kernel-pack job

The kernel pack SHALL ship a job `match-evidence`, triggered by the create and update of any
entity and run on a schedule, which matches as "Matching is graph-local first, then
search-widened" describes. A triggered run SHALL skip an entity that is not evidence: one with no
attachment, no authored `strength`, and of a kind whose `strength` default it does not know. The
scheduled run SHALL sweep evidence entities in random order within a time budget. The engine SHALL
NOT name `statement`, `evidence` or `strength`. The job runs only in a trusted vault.

#### Scenario: A filed contract is matched by the job

- **GIVEN** a trusted vault with an open statement on project/7 and a new artifact inside project/7
- **WHEN** the job runs for the artifact
- **THEN** it creates an ask about the artifact and the statement

#### Scenario: An ordinary note edit is skipped

- **WHEN** the job runs for a note with no attachment and no strength
- **THEN** it creates no ask

### Requirement: A proposal is an ask the owner answers

The job SHALL create one ask per proposed `(statement, document)` pair: the question names the
document and the claim, `about` links the document and the statement's owner, the body gives the
reason it matched, `options` are `accept` and `reject`, and `payload` holds the statement's owner,
its `content` and the document. On a later run, for `accept` it SHALL append the document to the
statement's `evidence` and for `reject` to its `rejected_evidence`, with a keyed update of that
one statement; then it SHALL delete the ask. It SHALL NOT ask about a pair already in either list
or already asked. It SHALL keep at most 25 of its asks open at once, asking more as the owner
answers.

#### Scenario: Accepting backs the claim

- **GIVEN** an ask proposing source/12 for "Robin works at Acme"
- **WHEN** the owner answers `accept` and the job runs
- **THEN** the statement's `evidence` holds source/12, its sibling statements are unchanged, and the ask is gone

#### Scenario: Rejecting is remembered in the vault

- **WHEN** the owner answers `reject` and the job runs
- **THEN** the statement's `rejected_evidence` holds source/12, the ask is gone, and the pair is not asked again

#### Scenario: An open ask is not asked twice

- **GIVEN** an open ask for a pair
- **WHEN** the job runs again for the same document
- **THEN** no second ask is created

#### Scenario: The owner is not flooded

- **GIVEN** 845 matching pairs and no open asks
- **WHEN** the job sweeps
- **THEN** it creates 25 asks, and one more for each one answered
