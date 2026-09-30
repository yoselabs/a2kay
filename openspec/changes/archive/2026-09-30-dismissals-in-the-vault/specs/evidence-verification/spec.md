## MODIFIED Requirements

### Requirement: Proposals carry a reason and survive reindex

The system SHALL persist each proposal with the statement it targets, the evidence entity
proposed, a score, and a human-readable reason naming which pass matched, so the queue is
reviewable without re-deriving the match. Proposals SHALL survive a reindex, which sweeps
derived nodes and edges.

The proposal store SHALL hold only pending matches. Every human decision about a proposal
SHALL be recorded in the vault, so a lost proposal store loses nothing that a matching run
cannot rebuild.

A proposal whose statement no longer exists SHALL be omitted on read. A statement's
identity is derived from its `content`, so editing that content is an identity change;
dropping orphans on read is what garbage-collects the stale proposal.

#### Scenario: Reindex does not clear the queue

- **GIVEN** a persisted pending proposal
- **WHEN** the vault is reindexed
- **THEN** the proposal is still pending

#### Scenario: Editing a statement's content retires its proposals

- **GIVEN** a pending proposal against a statement
- **WHEN** that statement's `content` is edited and the vault reindexed
- **THEN** the proposal is no longer listed

### Requirement: A dismissed proposal is never re-proposed

The system SHALL record a dismissal in the vault: it SHALL append the evidence entity, as a
link, to the statement item's `rejected_evidence` in the subject entity's file, through the
entity store. Subsequent matching runs SHALL NOT propose a `(statement, evidence)` pair whose
statement rejects that evidence, and the pending queue SHALL omit it. Dismissing a pair already
rejected SHALL write nothing and report that nothing changed. Dismissing against a uri that is
not a statement, or evidence that is not an entity, SHALL fail with `not_found`.

There is no `accepted` state: accepting is a vault write, after which the statement is no
longer open and stops matching on its own.

#### Scenario: Dismissal is durable across runs

- **GIVEN** a proposal the user dismissed
- **WHEN** matching runs again over the same evidence entity
- **THEN** it is not proposed again
- **AND** it is absent from the pending queue

#### Scenario: Dismissal is written to the statement

- **GIVEN** a pending proposal of `Acme contract` against a statement on `project/136`
- **WHEN** it is dismissed
- **THEN** that statement item in `project/136`'s file lists `Acme contract` under `rejected_evidence`
- **AND** its `evidence` is unchanged

#### Scenario: Dismissal survives a lost graph database

- **GIVEN** a dismissed proposal
- **WHEN** the graph database is deleted, the vault indexed from scratch, and matching run again
- **THEN** the pair is not proposed

#### Scenario: Editing the statement keeps its rejection

- **GIVEN** a dismissed proposal against a statement with no `id`
- **WHEN** the statement's `content` is edited and matching runs again
- **THEN** the pair is not proposed

#### Scenario: Dismissing twice writes nothing

- **GIVEN** a dismissed proposal
- **WHEN** it is dismissed again
- **THEN** the result reports `dismissed` false
- **AND** the subject entity's file is unchanged

#### Scenario: Accepting removes it from the queue without an accept state

- **GIVEN** a pending proposal
- **WHEN** the evidence ref is appended to the statement's `evidence` and the vault reindexed
- **THEN** the statement's `basis` rises above `asserted`
- **AND** the statement is no longer open, so the proposal no longer appears
