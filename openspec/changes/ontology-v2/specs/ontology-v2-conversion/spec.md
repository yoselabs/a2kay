## Purpose

A one-shot, reviewable conversion of an existing vault from the v1 kinds (statement, scoping_doc, note, timeline, stage, purchase_list, dropped_file) to the v2 kinds, so no entity is left in a kind that no longer exists.

## ADDED Requirements

### Requirement: Conversion reports before it writes

An admin conversion command SHALL run in dry-run mode by default and report, per mapping, how many entities it would convert, rename, move or delete, plus every entity it cannot map. It SHALL write only when called with an explicit apply flag.

#### Scenario: Dry run
- **WHEN** the conversion runs without the apply flag on a vault with 215 scoping_docs
- **THEN** it reports `scoping_doc → artifact: 215` and the vault is unchanged

### Requirement: Each v1 kind has one mapping

The conversion SHALL map: `scoping_doc` and `note` → `artifact` (old kind kept as `doc_type` when none is set); `purchase_list` → `register` with `item_kind: purchase`; `dropped_file` → `capture` (`unlinked` → `new`, `linked` → `absorbed` with `absorbed_into` from `belongs_to`); `timeline` → deleted when its body is the empty skeleton, otherwise its dated lines appended to a journal under the same parent; a `stage` folder → its children moved to the parent with `stage` set to the stage's slug; each `statements` entry → a `signal` `about` its owner when it has a date or `attributed_to`, otherwise a `claim` `about` its owner, with `evidence` carried over.

#### Scenario: A statement with attribution becomes a signal
- **GIVEN** a company with a statement `{content: "Runs 12k devices", attributed_to: "[[person/3]]"}`
- **WHEN** the conversion applies
- **THEN** a signal about the company carries that content and attribution and the company has no `statements` field

#### Scenario: An empty timeline is deleted
- **GIVEN** a timeline whose body is `# Timeline\n\n## \n\n- Created.`
- **WHEN** the conversion applies
- **THEN** the timeline file is gone

### Requirement: Conversion leaves no value outside an enum

The conversion SHALL map every stored value of an enum field to one the v2 kind accepts, using a declared table per kind (for example signal `corroborated` → `live`, decision `Proposed` → an `option`). A value with no mapping SHALL be listed in the dry-run report and SHALL block the apply until a mapping is added.

#### Scenario: An unmapped status stops the apply
- **GIVEN** a signal with `status: hunch` and no mapping for it
- **WHEN** the conversion runs with the apply flag
- **THEN** nothing is written and the report names the signal and the value

### Requirement: Conversion is one commit and leaves no broken link

An applied conversion SHALL commit as one vault history entry, SHALL rewrite every link that named a converted entity, and SHALL leave validation with no `link_target` or broken-reference finding it did not start with.

#### Scenario: Links follow the conversion
- **GIVEN** a decision linking `[[scoping_doc/scope-v2]]`
- **WHEN** the conversion applies
- **THEN** the decision links `[[artifact/scope-v2]]` and the vault history shows one conversion commit
