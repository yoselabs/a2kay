## ADDED Requirements

### Requirement: A position placeholder needs a parent

The meta-schema SHALL refuse a type whose `file_pattern` contains `{n}` but not
`{parent_path}`, with reason `ordinal_without_parent`. A position is counted inside a
parent's folder; a pattern with no parent has nothing to count within.

#### Scenario: A top-level numbered pattern is refused

- **GIVEN** a type definition with `file_pattern="Decisions/{n:04}-{slug}.md"`
- **WHEN** it is registered
- **THEN** registration fails with reason `ordinal_without_parent`
