## MODIFIED Requirements

### Requirement: The doctor reports content the write rules let through

`graph.doctor` SHALL add, over every entity it reads, these findings at `warn` severity unless
the kind overrides it, each counted in the report's `summary` under its check name:

- `title_missing`: the entity's title is absent or blank.
- `title_markup`: the title contains `[[`, `](` or `|`.
- `path_link`: the body has, outside code, a markdown link whose target is a `.md` path (with
  or without a `#` anchor) rather than a URL.
- `link_label_mismatch`: a `[[type/id|label]]` link, in the body or a link field, whose label
  shares no word with the target's title, aliases or id.
- `duplicate_entity`: another entity of the same kind has the same normalized title under the
  same parent, or the same body of at least 200 characters anywhere; one finding per group.
- `known_key_in_extra`: `extra` or `extra.k_frontmatter` holds a key that is a declared field
  of the kind, and the declared field is empty or holds a different value.

The checks SHALL name no kind; a code span or fenced block is never read as a link.

#### Scenario: A missing title is found

- **GIVEN** a journal file with no title
- **WHEN** `a2kay doctor` runs
- **THEN** the report holds a `title_missing` finding naming the journal
- **AND** `summary["title_missing"]` is 1

#### Scenario: Link markup in a title is found

- **WHEN** a company's title is `[[Acme]]`
- **THEN** the doctor reports `title_markup` for it

#### Scenario: A relative markdown link is found, a code example is not

- **GIVEN** a body with `[spec](../acme/readme.md)` in prose and the same text in backticks
- **WHEN** the doctor runs
- **THEN** it reports one `path_link`

#### Scenario: A label naming another entity is found

- **GIVEN** projects `Acme rollout` and `Zephyr pilot`, and a body linking `[[project/1|Zephyr pilot]]`
- **WHEN** the doctor runs
- **THEN** it reports `link_label_mismatch` for that link
- **AND** `[[project/1|Acme]]` is not reported

#### Scenario: Two entities with one title under one parent are found

- **GIVEN** two companies titled `Fabrikam` and `fabrikam `
- **WHEN** the doctor runs
- **THEN** it reports `duplicate_entity` naming both

#### Scenario: A declared key hiding in extra is found

- **GIVEN** a research with no `horizon` whose `extra.k_frontmatter.horizon` holds `ongoing`
- **WHEN** the doctor runs
- **THEN** it reports `known_key_in_extra` naming the key
- **AND** `extra.k_source` is never reported
