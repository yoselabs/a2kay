## MODIFIED Requirements

### Requirement: A long body reads as its lead and an outline

A plain `read` SHALL stay within 12,000 bytes: the UTF-8 bytes of the JSON response the client
receives, fields, ancestors, links and meta included. When the whole entity fits, the body SHALL
come back whole. Otherwise the body SHALL be its lead extended by whole sections (a body with
headings: it ends where a section starts, or inside the next section's own text by whole lines
up to its first sub-heading, the rest of that text then listed as line parts) or whole lines
(one without), as far as the budget holds it and the outline of the rest; `outline` SHALL list, one `{id, heading, level, chars}`
per section, what the body does not show; and `meta.truncated: true`. When nothing past the lead
fits, the body SHALL be the lead.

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
- **THEN** `body` starts with `# Big`, holds `part-0` and the next sections whole, and the response is at most 12,000 bytes
- **AND** `outline` lists the sections the body does not hold, in order, and `meta.truncated` is true

#### Scenario: A separator preamble is not a lead

- **GIVEN** a long body that opens with `---` and a blank line, then a `# title` and sections
- **WHEN** it is read
- **THEN** `body` does not start with `---` and holds prose

#### Scenario: A body that is one table leads with its first rows

- **GIVEN** a body of one markdown table of 300 long rows and no headings
- **WHEN** it is read
- **THEN** `body` is the table's header and as many rows as fit, cut at a row
- **AND** `outline` is line parts that together cover the rest of the table, each read back whole within 12,000 bytes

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
- **THEN** its outline (or its body) holds the second `Notes`, named `notes-2` in the outline, and reading `notes-2` returns it

#### Scenario: An unknown section is refused with a hint

- **WHEN** the project is read with `section="nope"`
- **THEN** it fails `unknown_section` with 20 ids in `details.allowed`, `big` and `part-0` first

#### Scenario: A body under one big heading fills with its lines

- **GIVEN** a call whose body is a summary line, then `## Transcript` over 200 long lines
- **WHEN** it is read
- **THEN** its body holds the summary, the heading and the first transcript lines, more than 8,000 bytes
- **AND** `outline` is line parts covering the rest of the transcript

#### Scenario: A cut read uses its room

- **GIVEN** a project whose body is `# Big` over 40 sections of 1,000 characters
- **WHEN** it is read
- **THEN** its body is more than 1,500 bytes and holds whole sections only

### Requirement: A read lists at most twenty links each way

`read` SHALL list the entity's authored links in one list, `links`, each row
`{ref, title, edge, dir}`: `dir` is `out` for a link the entity holds and `in` for a link another
entity holds to it; `edge` is the graph's edge type (a link field's name, or `mention` for a body
wikilink); `ref` and `title` name the entity at the other end, the title taken from the graph
index in the same query (no read per row). A link still waiting for its target SHALL be a row
with `ref` null and `title` the text as written. A `mention` row SHALL also carry `text`, the
wikilink's source as written in the body (`project/85|Acme` for `[[project/85|Acme]]`), so a
client can match each body wikilink to its row; no other row carries `text`. A row SHALL carry no
`type` (it is the ref's prefix) and no origin. Containment (`contained_in`) and owner-to-inline-item
edges SHALL NOT be rows in either direction: the parent chain is `ancestors`, the children are
`find(parent=…)`. Rows SHALL be distinct on `(ref, edge, dir)` (a waiting link on its text), and
ordered: link-field edges before `mention`; a link field's `out` before its `in`, a mention's
`in` before its `out` (an outgoing mention is in the body already); then by `edge`, then by
`ref`. At most 20 rows: past the cap, every `(edge, dir)` group SHALL keep its first two rows
and the rest SHALL fill in that order, so one large group cannot hide another. Whenever a link is left out — a child or
a row past the cap — the read SHALL carry `link_counts`: the number of distinct linked entities
per `<dir>:<type>:<edge>` over every link, children included (a waiting link counted under the
type `waiting`); `find(backlinks_of=…, edge=…)` and `find(outgoing_of=…, edge=…)` list them all.
When nothing is left out, `link_counts` SHALL be absent.

#### Scenario: Children are counted, not listed

- **GIVEN** project `1` with 25 child decisions and one project that mentions it
- **WHEN** `read(ref="project/1")` is called
- **THEN** `links` is exactly one row: the mentioning project, `edge` `mention`, `dir` `in`
- **AND** `link_counts["in:decision:contained_in"]` is 25

#### Scenario: Backlinks are capped and counted

- **GIVEN** project `1` with an `owner` link to person `12`, mentioned by 23 other projects
- **WHEN** it is read
- **THEN** `links` holds 20 rows, the `owner` row first, then 19 `in` `mention` rows sorted by ref
- **AND** `link_counts["in:project:mention"]` is 23

#### Scenario: A complete read carries no counts

- **GIVEN** project `1` mentioned by one project and with no children
- **WHEN** it is read
- **THEN** `links` lists that project once and `link_counts` is absent

#### Scenario: A child still lists its parent

- **WHEN** a decision nested under project `1` is read
- **THEN** its `ancestors` ends with `{ref: "project/1", title: …}`
- **AND** `links` has no row for the containment

#### Scenario: A field link and a body mention of one target are two rows

- **GIVEN** decision `3` whose field `about` links project `85` "Acme" and whose body says `[[project/85|Acme]]`
- **WHEN** decision `3` is read
- **THEN** `links` holds `{ref: "project/85", title: "Acme", edge: "about", dir: "out"}` before `{ref: "project/85", title: "Acme", edge: "mention", dir: "out", text: "project/85|Acme"}`

#### Scenario: A waiting link keeps its text

- **GIVEN** a journal entry whose body says `[[project/999|the old plan]]` and no entity answers to it
- **WHEN** it is read
- **THEN** `links` holds `{ref: null, title: "project/999|the old plan", edge: "mention", dir: "out", text: "project/999|the old plan"}`

#### Scenario: Every link group keeps a share

- **GIVEN** a claim whose `about` links 22 projects and whose `depends_on` links 22 claims
- **WHEN** it is read
- **THEN** `links` holds 20 rows, among them `about` rows and `depends_on` rows

#### Scenario: An incoming mention is not hidden by outgoing ones

- **GIVEN** project `1` whose body mentions 25 projects, and project `2` that mentions project `1`
- **WHEN** project `1` is read
- **THEN** `links` holds the `in` `mention` row from project `2`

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
  link waits for its target. A plain read SHALL leave out `extra` (what a migration kept and no
  kind declares) and name it in `omitted_fields`; `section="*"` SHALL include it;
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

#### Scenario: extra waits for the star

- **GIVEN** project `1` with `extra: {k_source: "Projects/001-x"}`
- **WHEN** it is read, and read with `section="*"`
- **THEN** the plain read has no `extra` in `fields` and `omitted_fields` is `["extra"]`
- **AND** the star read has `fields.extra` and no `omitted_fields`
