## ADDED Requirements

### Requirement: A link field is written as type/id or a name

Create and update SHALL accept a link field value — top level or inside an inline item — as a
`type/id` string, a name, a `[[…]]` string, or the `{ref, title}` mapping a read returns. A value
read and sent back unchanged SHALL write the same link. Resolution, refusal and storage follow
id-links ("A link field value resolves when it is written").

#### Scenario: A read value round-trips

- **GIVEN** a person whose read returns `employer: [{"ref": "company/85", "title": "Acme"}]`
- **WHEN** the person is updated with that same `employer` value
- **THEN** the write reports `changed: false`

#### Scenario: A legacy wikilink input is still accepted

- **GIVEN** company `Acme` with id 85
- **WHEN** a person is created with `employer: ["[[Acme]]"]`
- **THEN** the link is bound to `company/85` and stored `[[company/85|Acme]]`

### Requirement: A link field reads as ref and title

Read SHALL return each link field value as `{ref, title}`. `ref` SHALL be the target's `type/id`
as the graph currently binds it, or null while the link waits. `title` SHALL be the target's
current title when bound, else the text as written. A list field SHALL read as a list of these;
inline items' link fields SHALL read the same way. The stored display text SHALL NOT be returned
as the title of a bound link.

#### Scenario: A bound link reads with the target's current title

- **GIVEN** a person whose file holds `employer: ["[[company/85|Acme]]"]` and company 85 now titled `Acme Holdings`
- **WHEN** the person is read
- **THEN** `employer` is `[{"ref": "company/85", "title": "Acme Holdings"}]`

#### Scenario: A waiting link reads with a null ref

- **GIVEN** a person whose file holds `employer: ["[[Fabrikam]]"]` and nothing answers to `Fabrikam`
- **WHEN** the person is read
- **THEN** `employer` is `[{"ref": null, "title": "Fabrikam"}]`

#### Scenario: A link to a deleted entity reads as waiting

- **GIVEN** a person whose file holds `employer: ["[[company/85|Acme]]"]`
- **WHEN** company 85 is deleted and the person is read
- **THEN** `employer` is `[{"ref": null, "title": "Acme"}]`

#### Scenario: An inline item's link reads the same way

- **GIVEN** a person statement with `evidence: ["[[source/7|Acme contract]]"]`
- **WHEN** the person is read
- **THEN** the statement's `evidence` is `[{"ref": "source/7", "title": "Acme contract"}]`

### Requirement: A write reports unresolved body mentions

Body mentions SHALL keep `[[…]]` as their syntax and SHALL be stored as written. The result of a
create or update SHALL list, as `unresolved_mentions`, each body mention of the written entity
(outside code spans) that binds to no entity or to several, with the text as written and, when
several match, the candidates as `{ref, title}`. An unresolved mention SHALL NOT refuse the write.

#### Scenario: A mention of nothing is reported, not refused

- **GIVEN** nothing answers to `Fabrikam`
- **WHEN** a note is created with body `Met [[Fabrikam]] today`
- **THEN** the create succeeds and `unresolved_mentions` is `[{"text": "Fabrikam", "candidates": []}]`

#### Scenario: An ambiguous mention lists its candidates

- **GIVEN** companies `Acme` (id 85) and `Acme` (id 91)
- **WHEN** a note is updated with body `Call with [[Acme]]`
- **THEN** `unresolved_mentions` names `Acme` with candidates `company/85` and `company/91`

#### Scenario: A resolved mention is not reported

- **GIVEN** one person titled `Robin Vale`
- **WHEN** a note is created with body `Lunch with [[Robin Vale]]`
- **THEN** `unresolved_mentions` is empty
