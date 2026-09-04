# primitive-shelf Specification

## Purpose
The discipline that decides what a2kay extracts into shared micro-software instead of hand-rolling again. A living ledger at `docs/design/primitive-shelf.md` records each candidate with a one-line "stop caring about X" description and every known call site, and is consulted before a new private helper is written. Sightings drive a rule-of-three lifecycle; bug-fix and deep-plus-reusable candidates are born immediately rather than waiting for a third; candidates whose call sites have diverged are evicted rather than forced into a false shared abstraction.

## Requirements
### Requirement: a living primitive-shelf ledger records candidates and their call sites

The project SHALL maintain a primitive-shelf ledger (`docs/design/primitive-shelf.md`) listing
candidate primitives. Each shelved entry SHALL record a name, a one-line "stop caring about X"
description, and **every** known call site (`file:symbol`). The ledger SHALL be consulted before a
new private helper is hand-rolled, so a second occurrence of an existing pattern is recognized
rather than re-implemented.

#### Scenario: an entry records all of its call sites

- **WHEN** a pattern is shelved
- **THEN** the ledger entry lists every current call site
- **AND** a later promotion can refactor all of them together

#### Scenario: the shelf is checked before hand-rolling a helper

- **WHEN** a new helper is about to be written that matches an existing shelf entry
- **THEN** the existing entry's sighting count is incremented rather than a duplicate primitive created

### Requirement: sightings drive a rule-of-three lifecycle

A candidate SHALL progress by sighting count. The **first** sighting SHALL be written inline and
SHALL NOT be named on the shelf. The **second** sighting SHALL be recorded on the shelf (named, with
both call sites) and SHALL NOT be extracted. The **third** sighting SHALL trigger a promotion review
— a decision to extract into a T0/T1 module, refactoring all sites together — and SHALL NOT be an
automatic extraction; promotion proceeds only if the module is deep and the shared shape is clear.

#### Scenario: a first sighting is not shelved

- **WHEN** a pattern is used for the first time
- **THEN** it is written inline and not named on the shelf

#### Scenario: a second sighting is shelved, not extracted

- **WHEN** a pattern is used a second time
- **THEN** it is recorded on the shelf with both call sites
- **AND** it is not yet extracted into a shared module

#### Scenario: a third sighting triggers a promotion review

- **WHEN** a pattern is used a third time
- **THEN** a promotion review is opened to extract it and refactor all three sites together
- **AND** promotion is declined if the module would be shallow or the shared shape is unclear

### Requirement: bug-fix and deep-plus-reusable candidates are born now

A candidate SHALL bypass the shelf and be extracted immediately ("born now") when **either**: it
fixes a correctness bug, **or** it is a deep module with obvious external reuse. These escape
hatches SHALL be recorded on the shelf as born-now with their justification.

#### Scenario: a bug-fix primitive is born now

- **WHEN** a candidate's absence is the cause of a correctness bug (e.g. a non-atomic write)
- **THEN** it is extracted immediately regardless of sighting count

#### Scenario: a deep, externally-reusable primitive is born now

- **WHEN** a candidate is a deep module with obvious reuse beyond a2kay (e.g. managed-region)
- **THEN** it is extracted immediately regardless of internal sighting count

### Requirement: divergent candidates are evicted, not forced

A shelved candidate whose sightings **diverge** SHALL be evicted from the shelf rather than
promoted — that is, when the shared core is trivial while the per-use logic differs. The eviction
SHALL be recorded with its reason, so the coincidence is not re-shelved later.

#### Scenario: a count-2 entry whose uses diverge is evicted

- **WHEN** a shelved entry's two call sites are found to share only trivial code while their real
  logic differs
- **THEN** the entry is evicted with a recorded reason
- **AND** it is not promoted into a shared module

