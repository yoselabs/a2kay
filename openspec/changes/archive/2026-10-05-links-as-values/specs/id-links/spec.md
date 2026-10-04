## ADDED Requirements

### Requirement: A link field value is a link, not wikilink text

A value of a declared link field — top level or inside an inline item — SHALL be held in the
domain as a link with a target (an entity address, or none while waiting) and a display text.
Wikilink syntax SHALL exist only in the stored file form of a link field and in body text; the
write path, validation and the graph indexer SHALL NOT receive a link field value as `[[…]]` text.

#### Scenario: A stored link field reaches validation as a link

- **GIVEN** a person file with `employer: ["[[company/85|Acme]]"]` where company 85 is Acme
- **WHEN** the file is read and validated
- **THEN** validation sees one link with target `company/85` and text `Acme`, and no wikilink text

### Requirement: A link field value resolves when it is written

A link field value written as `type/id` or as a name SHALL be resolved at write time among the
kinds the field accepts (every kind for `link[any]`), matching the same keys a wikilink matches
(`type/id`, id, title, aliases, legal name; numeric ids padding-insensitive):

- one match SHALL bind the link to that entity;
- several matches SHALL refuse the write with `ambiguous_ref`, whose details name the `field`,
  the value as written (`text`) and every candidate as `{ref, title}` (`candidates`); nothing
  SHALL be written;
- no match SHALL store the link waiting, as written.

A string whose part before `/` is not a registered kind SHALL be read as a name.

#### Scenario: A unique name binds at write time

- **GIVEN** exactly one company titled `Acme`, with id 85
- **WHEN** a person is written with `employer: ["Acme"]`
- **THEN** the link is bound to `company/85`

#### Scenario: A name shared by two entities is refused with candidates

- **GIVEN** companies `Acme` (id 85) and `Acme` (id 91)
- **WHEN** a person is written with `employer: ["Acme"]`
- **THEN** the write is refused with `ambiguous_ref`
- **AND** the candidates are `company/85` and `company/91`, each with its title
- **AND** the person file is unchanged

#### Scenario: A name matching nothing is stored waiting

- **GIVEN** no entity answers to `Fabrikam`
- **WHEN** a person is written with `employer: ["Fabrikam"]`
- **THEN** the write succeeds and the link waits with text `Fabrikam`

#### Scenario: A type/id binds across a namesake of another kind

- **GIVEN** a company `Acme` (id 85) and a person titled `Acme`
- **WHEN** a note with `see_also: link[any]` is written with `see_also: "company/85"`
- **THEN** the link is bound to `company/85`

#### Scenario: A slash in a name is not an address

- **GIVEN** no kind named `r&d`
- **WHEN** a note is written with `see_also: "R&D/Ops"`
- **THEN** `R&D/Ops` is resolved as a name

### Requirement: A bound link field is stored anchored on type/id

A bound link field value SHALL be stored as `[[type/id|Title]]`, where `type/id` is the target's
canonical anchor and `Title` its title at write time (`[[type/id]]` when it has none). A waiting
value SHALL be stored as `[[<text as written>]]`. Characters `|`, `[` and `]` in a title SHALL NOT
appear in the stored display text.

#### Scenario: A name is stored as an anchored link

- **GIVEN** company `Acme` with id 85
- **WHEN** a person is written with `employer: ["Acme"]`
- **THEN** the file holds `employer: ["[[company/85|Acme]]"]`

#### Scenario: An anchored link survives a rename and a namesake

- **GIVEN** a person whose file holds `employer: ["[[company/85|Acme]]"]`
- **WHEN** company 85 is retitled `Acme Holdings` and a second company titled `Acme` is created
- **THEN** the person's `employer` link is still bound to `company/85`

#### Scenario: A waiting link is stored as written

- **WHEN** a person is written with `employer: ["Fabrikam"]` and nothing answers to it
- **THEN** the file holds `employer: ["[[Fabrikam]]"]`

### Requirement: A name-only link is anchored only when a2kay writes its entity

When the system writes an entity itself — a `create` or `update` through a2kay — it SHALL resolve
every link field value of that entity, including values already in the file that the write did
not send, and SHALL store each that binds uniquely in the anchored form `[[type/id|Title]]`. A
value already in the file that the write did not send and that binds to several candidates or to
none SHALL stay as written, without refusing the write. The system SHALL NOT rewrite a link in a
file it is not writing: no background or eager anchoring, and no rewrite of a file changed by
hand outside a2kay, whether or not the watcher has indexed it.

#### Scenario: An update through a2kay anchors a name-only link

- **GIVEN** a person file holding `employer: ["[[Acme]]"]`, and exactly one company Acme, id 85
- **WHEN** that person is updated through a2kay, changing any field
- **THEN** the saved file holds `employer: ["[[company/85|Acme]]"]`

#### Scenario: A hand edit is not rewritten

- **GIVEN** exactly one company Acme, id 85
- **WHEN** the owner edits the person file by hand to hold `employer: ["[[Acme]]"]` and the watcher indexes it
- **THEN** a2kay does not rewrite the file
- **AND** the file still holds `employer: ["[[Acme]]"]`

#### Scenario: A stored ambiguous name does not block an unrelated update

- **GIVEN** a person file holding `employer: ["[[Acme]]"]`, and two companies titled Acme
- **WHEN** that person is updated through a2kay with only `role: "CTO"`
- **THEN** the write succeeds and the file still holds `employer: ["[[Acme]]"]`

### Requirement: A link field is read from every spelling a file holds

Reading a link field from a file SHALL accept every form a vault holds, for a scalar or a list
field and inside inline items: `[[type/id|Title]]`, `[[type/id]]` (padded or not), `[[name]]`,
`[[name|display]]`, a bare `name` or `type/id` left by older files, and an unquoted YAML
`[[name]]` (loaded as a list holding a list of one string). Reading SHALL NOT rewrite the file.

#### Scenario: An old name-only link still reads

- **GIVEN** a person file written before this change with `employer: ["[[Acme]]"]`, and one company Acme
- **WHEN** the vault is indexed and the person is read
- **THEN** the `employer` edge is bound to Acme and the file is unchanged

#### Scenario: An unquoted wikilink in YAML still reads

- **GIVEN** a person file holding `manager: [[Robin Vale]]` without quotes, and one person Robin Vale
- **WHEN** the vault is indexed
- **THEN** the `manager` edge is bound to Robin Vale

## MODIFIED Requirements

### Requirement: Display-name resync scan

The system SHALL provide a maintenance operation that scans wikilinks in bodies and bound links in
link fields — top level and inside inline items — and, for each whose resolved target's current
title differs from its display text, rewrites the display text to the current title, leaving the
`type/id` anchor and link integrity untouched. The scan SHALL update only links already anchored
on `type/id`; it SHALL NOT anchor a name-only link, bound or waiting, and waiting links SHALL be
left as written. The scan is
idempotent, reports the number of links updated, writes through the entity store, and never runs
on the write path (a stale display name is not a broken link).

#### Scenario: Resync updates stale display text only

- **GIVEN** a link `[[research/152|Old Title]]` whose target's current title is "New Title"
- **WHEN** the resync scan runs
- **THEN** the link becomes `[[research/152|New Title]]`
- **AND** the anchor `research/152` is unchanged and the edge still resolves to the same node

#### Scenario: Resync updates a link field

- **GIVEN** a person whose file holds `employer: ["[[company/85|Acme]]"]` and company 85 retitled `Acme Holdings`
- **WHEN** the resync scan runs
- **THEN** the file holds `employer: ["[[company/85|Acme Holdings]]"]`

#### Scenario: Resync updates an inline item's link

- **GIVEN** a person statement with `evidence: ["[[source/7|Draft contract]]"]` and source 7 retitled `Signed contract`
- **WHEN** the resync scan runs
- **THEN** the statement's evidence reads `[[source/7|Signed contract]]`

#### Scenario: Resync does not anchor a name-only link

- **GIVEN** a person file holding `employer: ["[[Acme]]"]`, and exactly one company Acme, id 85
- **WHEN** the resync scan runs
- **THEN** the file still holds `employer: ["[[Acme]]"]`

#### Scenario: Resync is idempotent

- **WHEN** the resync scan runs twice over a vault whose display names already match
- **THEN** the second run updates zero links
