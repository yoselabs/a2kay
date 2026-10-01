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

The system SHALL record a match as an **ask** only. Matching SHALL NOT write the statement's
`evidence` list, at any score; only the owner's `accept` does. Silently treating a fuzzy match as
evidence is what asking exists to prevent.

#### Scenario: Matching leaves the vault untouched

- **GIVEN** an open statement and an arriving evidence entity that matches it
- **WHEN** matching runs
- **THEN** an ask is created
- **AND** the subject entity's `statements` frontmatter is unchanged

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
