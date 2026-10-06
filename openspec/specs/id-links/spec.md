# id-links Specification

## Purpose
How a wikilink binds to an entity. The canonical anchor is `[[type/id|name]]` — the tail of the target's `kay://entity/{type}/{id}` URI — which resolves to exactly that node regardless of what else shares its id or title. A bare id resolves only while it stays globally unambiguous, numeric ids are padding-insensitive while non-numeric ids are exact, display names resync by scan, and links inside code spans are not links at all.

## Requirements

### Requirement: Canonical link anchor is type/id

The system SHALL treat a wikilink of the form `[[type/id|name]]` as the canonical, unambiguous link, where `type/id` is the tail of the target's `kay://entity/{type}/{id}` URI (the anchor) and `name` is optional display text. The resolver SHALL bind such a link to exactly the node `kay://entity/{type}/{id}` when it exists, independent of any other node's id or title. A `type/id` anchor whose type is registered and whose node exists MUST resolve to that node and no other.

#### Scenario: type/id anchor binds unambiguously

- **GIVEN** both a project `152` and a research `152` exist
- **WHEN** a body contains `[[research/152|R152 substrate]]`
- **THEN** the link resolves to `kay://entity/research/152` (not the project)

#### Scenario: Display name does not affect resolution

- **GIVEN** research `152` has title "Something else"
- **WHEN** a link `[[research/152|Stale Name]]` is resolved
- **THEN** it still binds to `kay://entity/research/152` (the anchor decides, not the name)

### Requirement: Numeric ids are padding-insensitive; non-numeric ids are exact

The system SHALL treat an all-digit id as a padding-insensitive integer: an id and a link anchor are canonicalized to the unpadded integer form (`085` and `85` are the **same** identity), so both `[[85]]` and `[[085]]`, and both `[[project/85]]` and `[[project/085]]`, resolve to the one node. A non-numeric id (a slug such as `morgan`, or a letter-prefixed id such as `P095`) is matched **exactly** — it is a distinct identity, not equated to any bare number. This canonicalization applies uniformly to node identity, anchor resolution, bare-id resolution, and the id-mismatch check.

An entity address SHALL canonicalize its id when it is constructed, and SHALL refuse a type or id outside the `kay://` grammar at construction. No code path SHALL be able to hold an address whose numeric id is padded.

#### Scenario: Zero-padded link resolves to unpadded node

- **GIVEN** exactly one node whose canonical id is `85` (folder `Projects/085-x`)
- **WHEN** a body contains `[[085]]` (or `[[project/085]]`)
- **THEN** the link resolves to that node

#### Scenario: Slug id is matched exactly

- **GIVEN** a person node with id `morgan`
- **WHEN** a body contains `[[morgan]]`
- **THEN** it resolves to that node, and no numeric canonicalization is applied

#### Scenario: A padded id cannot be held as an address

- **GIVEN** a caller naming project `085`
- **WHEN** the address is constructed
- **THEN** it names `kay://entity/project/85`, and every verb given `085` answers as it does for `85`

#### Scenario: A malformed address is refused where it is built

- **GIVEN** a type `Project` or an id containing a slash
- **WHEN** an address is constructed from it
- **THEN** construction fails with a URI error, before any lookup runs

### Requirement: Bare id resolves only while globally unambiguous

The system SHALL continue to accept a bare `[[id|name]]` (or `[[title|name]]`) link, resolving it against any of the node's resolution keys — its canonical numeric `id`, its `title`, its `legal_name`, or any of its `aliases` — and binding only when exactly one node matches. When more than one node matches (an id that collides across types, e.g. `152`, or an alias shared by two entities), the link MUST remain a **pending** edge and MUST NOT be auto-bound to any candidate. Bare links are never silently mis-resolved.

#### Scenario: Ambiguous bare id stays pending

- **GIVEN** both a project `152` and a research `152` exist
- **WHEN** a body contains `[[152]]`
- **THEN** the edge is recorded as pending (unresolved), not bound to either node

#### Scenario: Unambiguous bare id still resolves

- **GIVEN** exactly one node has id `199`
- **WHEN** a body contains `[[199]]`
- **THEN** the link resolves to that node

#### Scenario: Alias resolves to its entity

- **GIVEN** a company node with id `059`, title `Acme`, and `aliases: ["Acme Co"]`
- **WHEN** a body contains `[[Acme Co]]`
- **THEN** the link resolves to the `059` node

#### Scenario: Legal name resolves to its entity

- **GIVEN** a company node with title `Contoso` and `legal_name: "Contoso Holdings LLP"`
- **WHEN** a body contains `[[Contoso Holdings LLP]]`
- **THEN** the link resolves to that node

#### Scenario: Ambiguous alias stays pending

- **GIVEN** two distinct nodes each carry the alias `Acme`
- **WHEN** a body contains `[[Acme]]`
- **THEN** the edge is recorded as pending, not bound to either node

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

### Requirement: Code-span wikilinks are excluded from body link extraction

A `[[wikilink]]` occurring inside a code span — an inline code span (`` `…` ``) or a fenced code
block (```` ``` ```` or `~~~`) — SHALL NOT be extracted as a link. It is a syntax example, not a
reference, so it produces no edge, no pending ref, and no broken-ref finding. Body link extraction
is shared by the graph indexer (edge extraction) and the validation service (ref checks) through a
single code-span-aware scan, so both agree. Wikilinks outside code spans are extracted exactly as
before; frontmatter relation values are unaffected (frontmatter is not markdown-rendered).

#### Scenario: An inline-code wikilink is not a link

- **GIVEN** an entity body containing the text ``the convention is `[[me]]` / `[[Me]]` `` and no
  entity resolving to `me`
- **WHEN** the vault is indexed and `graph.broken_refs()` / `graph.validate_vault()` run
- **THEN** no edge, no pending ref, and no broken-ref finding is produced for `[[me]]` or `[[Me]]`

#### Scenario: A fenced-code wikilink is not a link

- **GIVEN** a body with a fenced block containing `[[example]]` and a real `[[project/136]]` in prose
  outside the block, where `project/136` exists
- **WHEN** the vault is indexed
- **THEN** an edge is created for `[[project/136]]` and none for `[[example]]`

#### Scenario: A real wikilink next to a code example still resolves

- **GIVEN** a body ``rewrites every `[[link]]` when renaming [[person/56]]`` where `person/56` exists
- **WHEN** the vault is indexed
- **THEN** a link edge to `person/56` is created and the code-span `[[link]]` is ignored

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

A link field value that a `create` or `update` sends, written as `type/id` or as a name, SHALL be
resolved at write time among the kinds the field accepts (every kind for `link[any]`). It is
matched on the same keys a wikilink matches (`type/id`, id, title, aliases, legal name; numeric
ids padding-insensitive):

- an explicit `type/id` of a registered kind (also written `[[type/id]]`, `[[type/id|label]]` or
  `{ref, title}`) that names an entity SHALL bind to it. One that names no entity SHALL refuse
  the write with `validation_failed`, holding a `link_not_found` finding that names the `field`,
  the value as written (`text`) and up to three `candidates` as `{ref, title}`: the entities of
  that kind closest to the value;
- a name with one match SHALL bind the link to that entity;
- a name with several matches SHALL refuse the write with `ambiguous_ref`, whose details name the
  `field`, the value as written (`text`) and every candidate as `{ref, title}` (`candidates`);
- a name with no match whose text is address-shaped (a lowercase identifier, `/`, an id, such as
  `decisin/188`) SHALL refuse the write with a `link_not_found` finding. The finding says the
  kind is not registered and lists as `candidates` the entity the closest kind's address names,
  when there is one. Its reason names the closest kinds;
- any other name with no match SHALL be stored as plain text, without brackets: a waiting
  `frontmatter_ref` that binds when an entity answering to it appears, and never a broken ref.
  The write result's `warnings` SHALL say so (`unbound_link: <field> holds '<text>' …`), with
  up to three closest entities when there are any.

A value the entity already holds in that field SHALL be kept as stored, whatever it is (a
waiting name, an anchor at a deleted entity, plain text the lift kept). It SHALL NOT be refused
or rewritten, so a read sent back writes unchanged. Nothing is written when the write is
refused. A string whose part before `/` is not a registered kind SHALL be resolved as a name
first.

The rule keeps two things true at once: the vault holds zero broken refs (`graph.broken_refs()`
counts only waiting `[[…]]` values), and a call's link fields can keep the attendee names the
lift could not match, as plain text.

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
- **THEN** the write succeeds and the file holds `Fabrikam` without brackets
- **AND** the `employer` edge waits with origin `frontmatter_ref`, and `graph.broken_refs()` does not list it
- **AND** the result's `warnings` hold an `unbound_link` warning naming `employer` and `Fabrikam`

#### Scenario: An explicit ref to a missing entity is refused with candidates

- **GIVEN** a decision `decision/188` and no `decision/1888`
- **WHEN** a capture is updated with `absorbed_into: "decision/1888"`
- **THEN** the call fails with `validation_failed`, holding a `link_not_found` finding for `absorbed_into`
- **AND** its `candidates` include `decision/188`
- **AND** the capture file is unchanged

#### Scenario: A misspelled kind is refused with what it meant

- **GIVEN** a decision `decision/188` and no kind named `decisin`
- **WHEN** a capture is updated with `absorbed_into: "decisin/188"`
- **THEN** the call fails with `validation_failed`, holding a `link_not_found` finding for `absorbed_into` whose reason names `decision`
- **AND** its `candidates` are `[{ref: "decision/188", title: …}]`

#### Scenario: A value already held is kept as stored

- **GIVEN** a call whose `people` holds the plain text `Sam Okoro`, which names no entity
- **WHEN** the call is updated with `people: ["Sam Okoro", "person/1"]`, `person/1` existing
- **THEN** the write succeeds, `Sam Okoro` is still stored as plain text and `person/1` is anchored

#### Scenario: A type/id binds across a namesake of another kind

- **GIVEN** a company `Acme` (id 85) and a person titled `Acme`
- **WHEN** a note with `see_also: link[any]` is written with `see_also: "company/85"`
- **THEN** the link is bound to `company/85`

#### Scenario: A slash in a name is not an address

- **GIVEN** no kind named `r&d`
- **WHEN** a note is written with `see_also: "R&D/Ops"`
- **THEN** `R&D/Ops` is resolved as a name, and stored as plain text when nothing answers to it

### Requirement: A bound link field is stored anchored on type/id

A bound link field value SHALL be stored as `[[type/id|Title]]`, where `type/id` is the target's
canonical anchor and `Title` its title at write time (`[[type/id]]` when it has none). A name a
write sends that binds to nothing SHALL be stored as plain text, as written. A value kept as the
entity already held it SHALL keep its stored spelling. Characters `|`, `[` and `]` in a title
SHALL NOT appear in the stored display text.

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
- **THEN** the file holds `employer: ["Fabrikam"]`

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
