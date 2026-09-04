# purchase-list-kind Specification

## Purpose
The `purchase_list` kind, nested one level under a project or research, with its line items carried as statements rather than as a bespoke block — so items are queryable and evidence-linkable like any other claim in the vault.


## Requirements

### Requirement: Purchase list type nested under Project or Research

The system SHALL register the kernel `purchase_list` type with `file_pattern="{parent_path}/purchase-lists/{slug}.md"` where `{parent_path}` resolves from the parent context at creation. The `purchase_list` type SHALL NOT declare a child-side required parent relation; its valid parents (`project`, `research`) are derived from the parents whose composition includes `purchase_list`. The `purchase_list` type SHALL have `shape: leaf`.

#### Scenario: Purchase list slot under Research

- **GIVEN** research R148 exists at `Researches/148-guitar-amp-combo-istanbul/`
- **WHEN** `entity.create(type="purchase_list", parent="R148", slug="kazakhstan-trip")` is called
- **THEN** the file is created at `Researches/148-guitar-amp-combo-istanbul/purchase-lists/kazakhstan-trip.md`

#### Scenario: Multiple purchase lists coexist under one parent

- **GIVEN** a `purchase_list` already exists at `.../purchase-lists/kazakhstan-trip.md`
- **WHEN** `entity.create(type="purchase_list", parent="R148", slug="istanbul-backup")` is called
- **THEN** a second, independent file is created at `.../purchase-lists/istanbul-backup.md`

### Requirement: Purchase list fields and line items as statements

The `purchase_list` type SHALL declare fields `title` (`string`, required), `status` (`string`, optional), `aliases` (`list[string]`, optional), and `legal_name` (`string`, optional — the standard kernel identity fields shared by every other kind), and SHALL set `supports_statements: true`. Line items SHALL be represented as entries in the canonical `statements` field (`content` = item description, `evidence` = price/vendor source link, `attributed_to` = who recommended it) rather than a bespoke `items:` schema.

#### Scenario: A purchase list's items are statements

- **WHEN** a `purchase_list` is created with `statements: [{content: "Boss Katana Mini X, ~4500 TL", evidence: ["[[source/...|listing]]"]}]`
- **THEN** it validates clean using the same `statements` validation as any other `supports_statements` kind
