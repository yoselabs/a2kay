## ADDED Requirements

### Requirement: A kind may be placed at the root or under a parent

A kind MAY declare both a root file pattern and a nested file pattern. A create with a parent SHALL use the nested pattern; a create without one SHALL use the root pattern. A kind that declares only a nested pattern SHALL keep refusing a create without a parent (`parent_required`).

#### Scenario: Journal at the root
- **GIVEN** `journal` declares `Journals/{yyyy}/{mm}/{date}.md` and `{parent_path}/journal/{yyyy}/{mm}/{date}.md`
- **WHEN** a journal for 2026-10-02 is created with no parent
- **THEN** its file is `Journals/2026/10/2026-10-02.md`

#### Scenario: Journal under a project
- **WHEN** the same journal is created with parent `project/7`
- **THEN** its file is under `Projects/007-<slug>/journal/2026/10/`

### Requirement: Status values outside a kind's enum are refused

A write that sets a field to a value outside that field's declared `enum` SHALL be refused with reason `invalid_status` when the field is `status`, and `invalid_value` otherwise. The finding SHALL name the value and the values the field accepts.

#### Scenario: New write with a stray status
- **WHEN** a claim is created with `status: validated`
- **THEN** the write is refused with reason `invalid_status`

#### Scenario: A field other than status
- **WHEN** an artifact is created with `strength: authoritative`
- **THEN** the write is refused with reason `invalid_value` naming the accepted strengths

### Requirement: A kind may require a field when another field has a value

A kind MAY declare conditions: when one or more fields hold given values, it requires fields (`require`), at least one of several fields (`require_one_of`), a body section (`require_section`), or forbids values (`disallow`). A field counts only when it has content. A violation SHALL be refused with reason `required_field`, `missing_section`, or `invalid_status` / `invalid_value`, naming the condition that fired. `ontology.describe` SHALL list a kind's conditions.

#### Scenario: Refuted needs counter-evidence
- **GIVEN** `claim` declares "when status is refuted, one of refuted_by or counter_evidence is required"
- **WHEN** a claim is set to `status: refuted` with neither
- **THEN** the write is refused with reason `required_field`

### Requirement: A kind may declare unique fields

A kind MAY declare `unique:` fields. A create or save that gives such a field a value another entity of the same kind already holds SHALL be refused with reason `duplicate_value`, naming the field and the existing entity. Both entity stores SHALL answer the same way.

#### Scenario: Same URL twice
- **GIVEN** `source` declares `unique: [url]` and a source with `url: https://example.com/a`
- **WHEN** another source is created with that `url`
- **THEN** the write is refused with reason `duplicate_value` naming the first source

## REMOVED Requirements

### Requirement: statement is a kernel-pack inline kind
**Reason**: `statement` is removed (ontology-v2 D3): a dated fact about a holder is a `signal` about it, an undated judgement is a `claim` about it.
**Migration**: The ontology-v2 conversion turns every `statements` entry into a signal or claim `about` its owner. Inline-kind machinery remains for `employment`.
