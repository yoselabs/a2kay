# evidence-verification Specification

## Purpose
Statements that have no resolved evidence get candidate evidence proposed for them — matched graph-local first, then widened to search. A proposal is only ever a proposal: it never attaches evidence and never changes a statement's basis, it carries a reason, it survives reindex, and once dismissed — recorded in the vault on the statement — it is never proposed again. Matching runs when evidence arrives with an interval backstop, and pending proposals are surfaced for triage, so the human decision stays a human decision.

## Requirements

### Requirement: Only statements with no resolved evidence are candidates

The system SHALL treat a statement as **open** — and therefore a candidate for evidence
matching — only when none of its `evidence` edges is bound to an entity whose `strength` is
above `asserted`. A statement that already carries such evidence SHALL NOT be proposed against:
the strongest evidence decides how well a claim is backed, so more evidence changes nothing the
queue exists for.

#### Scenario: A statement with no evidence is open

- **GIVEN** a statement with no `evidence`
- **WHEN** open statements are collected
- **THEN** it is included

#### Scenario: A statement that already has evidence is not open

- **GIVEN** a statement whose `evidence` is bound to an artifact with strength `documented`
- **WHEN** open statements are collected
- **THEN** it is excluded

### Requirement: Matching is graph-local first, then search-widened

The system SHALL, on evidence arrival, collect candidate open statements by two passes and
return their union, ranked and capped:

- **graph-local** — statements on the arriving entity's container parent, on entities it
  links to, and on entities that link to it. This pass SHALL NOT depend on the entity's
  text, so it works before any projection has filled the body.
- **search-widened** — statements whose `content` lexically matches the arriving entity's
  text.

A graph-local match SHALL rank above a search-only match, because a structural connection
is a stronger signal of relevance than word overlap. The number of proposals per arriving
entity SHALL be capped.

#### Scenario: A linked document matches without any text

- **GIVEN** an entity with an open statement, and a new evidence entity that links to it
- **AND** the evidence entity's body is empty (projection has not run)
- **WHEN** matching runs
- **THEN** the open statement is proposed via the graph-local pass

#### Scenario: An unlinked dropped file still matches on content

- **GIVEN** an open statement whose `content` mentions a distinctive term
- **AND** a new evidence entity that links to nothing but whose text contains that term
- **WHEN** matching runs
- **THEN** the open statement is proposed via the search pass

#### Scenario: Graph-local outranks search-only

- **GIVEN** one statement matched structurally and another matched only by text
- **WHEN** the proposals are ranked
- **THEN** the structurally matched one sorts first

#### Scenario: Proposals are capped per arriving entity

- **GIVEN** an arriving entity that matches more open statements than the cap
- **WHEN** matching runs
- **THEN** no more than the cap are persisted

### Requirement: A proposal never attaches evidence or changes basis

The system SHALL persist a match as a **proposal** only. It SHALL NOT write the statement's
`evidence` list, at any score. Silently treating a fuzzy match as evidence is what the proposal
queue exists to prevent.

#### Scenario: Matching leaves the vault untouched

- **GIVEN** an open statement and an arriving evidence entity that matches it
- **WHEN** matching runs
- **THEN** a proposal is persisted
- **AND** the subject entity's `statements` frontmatter is unchanged
- **AND** the statement is still open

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

### Requirement: Matching runs on evidence arrival with an interval backstop

The system SHALL run matching reactively when an entity that could be evidence is created
or updated, and SHALL also re-sweep on an interval to cover a missed event or an entity
that only became matchable once its projected body filled in. Entities that cannot be
evidence — carrying neither an attachment nor an evidence strength — SHALL NOT enqueue
matching work.

#### Scenario: A newly adopted inbox file is matched

- **GIVEN** an open statement
- **WHEN** the drop-folder sweep adopts a document
- **THEN** matching runs for that document

#### Scenario: An ordinary note edit does not enqueue matching

- **WHEN** an entity with no attachment and no evidence strength is updated
- **THEN** no matching work is performed for it

#### Scenario: The backstop re-matches after projection fills the body

- **GIVEN** an evidence entity that matched nothing while its body was empty
- **WHEN** its projection fills the body and the backstop sweep runs
- **THEN** it is matched again against open statements

### Requirement: Pending proposals are surfaced for triage

The system SHALL surface pending evidence proposals on two agent-facing paths, mirroring
the drop-folder inbox: `meta.intro` SHALL offer a section reporting them so a session
raises them conversationally, and `graph.validate_vault` SHALL report one finding per
pending proposal so the queue is checkable.

The `intro` section SHALL be tiered against the L0 manifest budget: at L0 it SHALL report
the pending total without listing entries, and at L1 (`detail=True`) it SHALL list them
capped at `max_entities_per_section`, reporting shown-versus-total. It SHALL report zero
when nothing is pending.

#### Scenario: intro reports the pending count at L0

- **GIVEN** a pending proposal
- **WHEN** `meta.intro` is called without `detail`
- **THEN** the section reports a total of one and lists no entries

#### Scenario: intro lists pending proposals at L1

- **GIVEN** two pending proposals
- **WHEN** `meta.intro` is called with `detail=True`
- **THEN** both are listed with their statement and proposed evidence

#### Scenario: intro stays quiet when there is nothing to triage

- **GIVEN** no pending proposals
- **WHEN** `meta.intro` is called
- **THEN** the section reports zero and adds no entries

#### Scenario: validate_vault counts pending proposals

- **GIVEN** a pending proposal
- **WHEN** `graph.validate_vault` runs
- **THEN** the report contains a finding for it at `info` severity
- **AND** the report's summary counts it
