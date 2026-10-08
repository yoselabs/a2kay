## ADDED Requirements

### Requirement: find's where takes operator maps, null and plain values

`find(where=…)` SHALL accept a condition both as `{"field>=": v}` and as `{"field": {">=": v, "<": w}}`;
a value SHALL be text, a number or true/false; `{"field": null}` SHALL match entities with no value for
the field and `{"field!=": null}` those with one. An operator other than `=`, `!=`, `>=`, `>`, `<=`,
`<` SHALL be refused with the valid ones. A negative `limit` SHALL be refused `invalid_argument`.

#### Scenario: Two spellings, one condition
- **WHEN** `find(type="project", where={"created>=": "2020-01"})` and `where={"created": {">=": "2020-01"}}` are called
- **THEN** both return the same total

#### Scenario: Missing and present
- **GIVEN** projects 1 and 2 with `tags`, projects 10 and 100 without
- **WHEN** `where={"tags": null}` and `where={"tags!=": null}` are called
- **THEN** the first returns 10 and 100, the second 1 and 2

### Requirement: find's default order puts numbers in number order

Without `order`, `find` SHALL list rows by kind, then by id with an all-digit id compared as a number
and any other id after them as text, paging by keyset in that order.

#### Scenario: Ids 1, 2, 10, 100
- **WHEN** `find(type="project")` is called over projects 1, 2, 10 and 100
- **THEN** they come in that order
