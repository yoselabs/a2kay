## ADDED Requirements

### Requirement: A link field value must be readable as a link

A value of a link field (top level or inside an inline item) that cannot be read as a link SHALL
produce a `link_format` finding, which SHALL block a write. A value is readable as a link when it
is a non-empty `type/id`, a non-empty name, a well-formed `[[…]]`, or a `{ref, title}` mapping
whose `ref` is a `type/id` or whose `title` is non-empty. A bare name or `type/id` SHALL NOT
produce a finding.

#### Scenario: A bare name is accepted

- **GIVEN** a person whose `statements` item has `evidence: ["Acme contract"]`
- **WHEN** the person is written
- **THEN** no `link_format` finding is produced

#### Scenario: An empty or malformed value is refused

- **WHEN** a person is written with `employer: ["", "[[Acme"]`
- **THEN** the write is refused with a `link_format` finding for each value

#### Scenario: A mapping with neither ref nor title is refused

- **WHEN** a person is written with `employer: [{"ref": null, "title": ""}]`
- **THEN** the write is refused with a `link_format` finding

## MODIFIED Requirements

### Requirement: A link points at a kind its field accepts

A link field value whose target is an entity of a kind the field does not accept SHALL produce a
`link_target` finding, which SHALL block a write. The target is the link's `type/id` anchor when
it has one; a name with no match among the accepted kinds and exactly one match outside them SHALL
be judged by that match. A value that resolves to nothing SHALL NOT produce one: a forward
reference is allowed. A name with several matches among the accepted kinds is `ambiguous_ref`
(id-links), not `link_target`.

#### Scenario: A link to the wrong kind is refused

- **GIVEN** `person.employer: list[link[company]]` and an existing call `intro-call`
- **WHEN** a person is written with `employer: ["intro-call"]`
- **THEN** the write is refused with a `link_target` finding

#### Scenario: An anchor at the wrong kind is refused

- **GIVEN** `person.employer: list[link[company]]` and an existing person `person/12`
- **WHEN** a person is written with `employer: ["person/12"]`
- **THEN** the write is refused with a `link_target` finding

#### Scenario: A link to a missing entity is allowed

- **WHEN** a person is written with `employer: ["Fabrikam"]` and no such entity exists
- **THEN** no `link_target` finding is produced

## REMOVED Requirements

### Requirement: A link is written as a wikilink

**Reason**: The agent no longer authors wikilink syntax for link fields; it writes `type/id` or a
name, and the file store renders the stored form (links-as-values, D-L1/D-L2). A bare value is
input, not an error.
**Migration**: Write `employer: ["company/85"]` or `employer: ["Acme"]`. `[[…]]` input is still
accepted. What `link_format` still refuses is in "A link field value must be readable as a link".
