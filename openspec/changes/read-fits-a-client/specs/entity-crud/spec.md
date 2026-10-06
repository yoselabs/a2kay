## MODIFIED Requirements

### Requirement: A long body reads as its lead and an outline

A plain `read` SHALL stay within 12,000 bytes: the UTF-8 bytes of the JSON response the client
receives, fields, ancestors, links and meta included. When the whole entity fits, the body SHALL
come back whole. Otherwise the body SHALL be its lead with `outline`, one
`{id, heading, level, chars}` per section, and `meta.truncated: true`.

The lead SHALL NOT be empty for a body with any text: blank lines, thematic breaks, HTML
comments and a stray YAML block at its top SHALL be skipped; it SHALL be the text before the first section when that
holds prose, else the first paragraph(s) with the headings above them, at most 1,500 bytes, cut
at a paragraph boundary, else a line, else a word.

The outline SHALL fit the response: the deepest heading level SHALL fold into its parent while it
does not, and a body whose single level still does not fit SHALL be outlined as line parts.
A body with no headings SHALL be outlined as line parts whose ids are `lines:A-B`, cut at blank
lines where it can, each small enough to come back whole as a section. Text before the first
heading that the lead does not show SHALL be listed as line parts too. Every part of the body
SHALL be reachable by reading outline ids, and the ids of a section's own outline.

`read(ref, section=<id>)` SHALL return that section, budgeted the same way, as a section read:
`ref`, `type`, `id`, `title`, `section`, `meta.version` (and `meta.truncated` and `outline` when
it was cut), without `fields`, `ancestors`, `links` or `link_counts`. `section="*"` SHALL return
the whole entity with the whole body. Section ids SHALL be the same in every outline: those of
the whole body, deduplicated in document order. An unknown id SHALL fail `unknown_section` with
`details.section` and up to 20 valid ids in `details.allowed`.

#### Scenario: A short body comes back whole

- **WHEN** an entity whose body is `Short.` is read
- **THEN** `body` is `Short.`, `outline` is absent and `meta` has no `truncated`

#### Scenario: The budget counts the whole response, not the body alone

- **GIVEN** a project with a 10,000-byte body and twenty links whose titles are long
- **WHEN** it is read
- **THEN** the response is at most 12,000 bytes and its body is a lead and an outline

#### Scenario: A long body is its lead and an outline

- **GIVEN** a project whose body is `# Big` over 40 sections of 1,000 characters
- **WHEN** it is read
- **THEN** `body` starts with `# Big`, holds the first section's opening paragraph, and is at most 1,500 bytes
- **AND** `outline` lists the 40 sections, `part-0` first, and `meta.truncated` is true

#### Scenario: A separator preamble is not a lead

- **GIVEN** a long body that opens with `---` and a blank line, then a `# title` and sections
- **WHEN** it is read
- **THEN** `body` does not start with `---` and holds prose

#### Scenario: A body that is one table leads with its first rows

- **GIVEN** a body of one markdown table of 300 long rows and no headings
- **WHEN** it is read
- **THEN** `body` is the table's header and first rows, cut at a row, at most 1,500 bytes
- **AND** `outline` is line parts that together cover the table, each read back whole within 12,000 bytes

#### Scenario: Every heading is reachable

- **GIVEN** a body of several thousand words under many headings, three levels deep
- **WHEN** it is read, and each outline id is read, and each id in those outlines
- **THEN** every heading of the body was returned as some read's `section`

#### Scenario: One section by its id

- **WHEN** the same project is read with `section="part-7"`
- **THEN** `body` starts with `## Part 7` and does not contain `## Part 8`
- **AND** the result carries `section="part-7"` and `meta.version`, and no `fields`, `ancestors`, `links` or `link_counts`

#### Scenario: The star is the whole entity

- **WHEN** the project is read with `section="*"`
- **THEN** `body` is the whole body and `fields` and `links` are present

#### Scenario: A section's outline names ids as the whole body does

- **GIVEN** a long body with `### Notes` under `## A` and again under `## B`
- **WHEN** section `b` is read
- **THEN** its outline names the second `Notes` as `notes-2`, and reading `notes-2` returns it

#### Scenario: An unknown section is refused with a hint

- **WHEN** the project is read with `section="nope"`
- **THEN** it fails `unknown_section` with 20 ids in `details.allowed`, `big` and `part-0` first

### Requirement: Read returns the entity: fields, body, meta and relations

The system SHALL, on `read(ref, section?)`, return
`{ref, type, id, title, ancestors, fields, body, meta, outline?, links, link_counts?}`:

- `ref` is `type/id`, whatever name the caller addressed it by (mcp-surface);
- `ancestors` is the containment chain, root first, each `{ref, title}` with titles from the
  graph index; its last element is the parent; empty for a top-level entity; a cycle or a chain
  past the containment depth bound ends it, never fails the read. There is no separate `parent`
  key;
- `fields` is the entity's effective fields ("A read shows a kind's defaults"), excluding
  `title` and every server-owned key; a link field value is `{ref, title}`, `ref` null while the
  link waits for its target;
- `body` is budgeted, and `outline` present when it was cut ("A long body reads as its lead and
  an outline");
- `meta` is the typed server-owned envelope (`created`, `updated`, `version`, `attachments`,
  `projection` when the kind projects, `defaulted`, `truncated`);
- `links` and `link_counts` are as "A read lists at most twenty links each way" says.

A read of one named section is the exception: it carries `section` and leaves out `ancestors`,
`fields`, `links` and `link_counts` ("A long body reads as its lead and an outline").

`meta.version` is the content-hash token a later `update` passes as `version`. A missing
entity fails `not_found`; an entity whose stored document does not parse fails
`entity_unreadable`.

#### Scenario: Read returns the documented shape

- **GIVEN** project `136` titled "Acme Rollout" with `status: open` and an `owner` link to person `12` "Robin Vale"
- **WHEN** `read(ref="project/136")` is called
- **THEN** the result has `ref="project/136"`, `title="Acme Rollout"`, `fields` holding `"status": "open"` and `"owner": {"ref": "person/12", "title": "Robin Vale"}`, a `links` row `{ref: "person/12", title: "Robin Vale", edge: "owner", dir: "out"}`, and a non-empty `meta.version`
- **AND** it has no `path`, `frontmatter`, `uri`, `parent`, `backlinks`, `outgoing` or `section` member

#### Scenario: Read includes backlinks

- **GIVEN** project `136` exists and `adr/1` titled "Use DuckDB" has a `project` field linking to it
- **WHEN** `read(ref="project/136")` is called
- **THEN** `links` contains `{ref: "adr/1", title: "Use DuckDB", edge: "project", dir: "in"}`

#### Scenario: A nested entity carries its breadcrumb

- **GIVEN** register item `7` inside register `2`, which is inside project `85` titled "Acme"
- **WHEN** `read(ref="register_item/7")` is called
- **THEN** `ancestors` is `[{ref: "project/85", title: "Acme"}, {ref: "register/2", title: …}]`
- **AND** the result has no `parent` key

#### Scenario: A neighbour joined by two edges is listed once

- **GIVEN** a decision nested under `project/136` whose body also mentions `[[project/136]]`
- **WHEN** the project and the decision are read
- **THEN** the project's `links` hold the decision once, as an `in` `mention` row
- **AND** the decision's `links` hold `project/136` once, as an `out` `mention` row, and its `ancestors` end with `project/136`

#### Scenario: Read of missing entity returns typed error

- **WHEN** `read(ref="project/nonexistent")` is called
- **THEN** the call fails with code `not_found`

#### Scenario: Read of an unparseable entity returns typed error

- **GIVEN** the stored document of `project/136` has an unclosed frontmatter fence
- **WHEN** `read(ref="project/136")` is called
- **THEN** the call fails with code `entity_unreadable`, `details.ref == "project/136"` and a one-line `details.cause`
