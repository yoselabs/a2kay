## ADDED Requirements

### Requirement: the content lift keeps one copy of a doubled body

The content lift SHALL have a `bodies` step. Where an entity's body is text followed by its K
file's text (from the K file's first `# heading` line), the step SHALL keep the K text, and SHALL
move each part of the text before it (the preamble and each section) after the K text, under
`## From the July summary` with its heading one level deeper, unless the K text covers the part:
at least three quarters of its words occur in the K text and it links no entity the K text does
not link. A text before the K text shaped like a frontmatter block SHALL leave the entity
unchanged and be counted.

#### Scenario: a summary the K text covers is dropped

- **GIVEN** an entity whose body is a short summary followed by its K file's text, and every summary part's words occur in the K text
- **WHEN** the `bodies` step is planned
- **THEN** the new body is the K text alone

#### Scenario: what only the summary says is kept

- **GIVEN** a summary part the K text does not cover, or that links an entity the K text does not link
- **WHEN** the `bodies` step is planned
- **THEN** the part follows the K text under `## From the July summary`

#### Scenario: a leftover frontmatter block is no summary

- **GIVEN** an entity whose body is a `key: value` block followed by its K file's text
- **WHEN** the `bodies` step is planned
- **THEN** the entity is not changed and the step counts it as skipped
