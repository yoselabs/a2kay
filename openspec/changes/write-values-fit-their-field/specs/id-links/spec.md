## MODIFIED Requirements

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
