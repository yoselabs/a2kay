## MODIFIED Requirements

### Requirement: Link fields become edges named after the field

For each declared link field of an entity — or of an inline item — the indexer SHALL emit one edge
per link value, from the entity (or item node) to the target, with `edge_type` equal to the field
name. The indexer SHALL take each value as the link the file store parsed, never by re-reading
wikilink text. The edge's key SHALL be the link's `type/id` anchor when it has one, else its text,
in the form resolution compares. A value stored `[[…]]` SHALL carry `origin="wikilink"`; a bare
value found in an old file SHALL carry `origin="frontmatter_ref"`. Both resolve through the
waiting-and-bind path. For each inline-kind field the indexer SHALL emit an edge from the owner to
each item node with `edge_type` equal to the field name and `origin="derived"`.

#### Scenario: A claim's links are edges named after its fields

- **GIVEN** a person statement with `link: "[[company/85|Acme]]"`, `evidence: ["[[source/7|Acme contract]]"]`,
  `attributed_to: "[[person/12|Sam Okoro]]"`, all existing
- **WHEN** the vault is indexed
- **THEN** a `statements` edge runs person → statement with `origin="derived"`
- **AND** `link`, `evidence` and `attributed_to` edges run from the statement to each target

#### Scenario: An anchored field link and its old name-only spelling are keyed apart

- **GIVEN** a person with `employer: ["[[company/85|Acme]]"]` and a second person with `employer: ["[[Acme]]"]`
- **WHEN** the vault is indexed
- **THEN** the first edge's key is `company/85` and the second's is `Acme`
- **AND** both bind to company 85 while it is the only company titled Acme

#### Scenario: A missing evidence target binds later

- **GIVEN** a statement whose `evidence` is stored `[[Future invoice]]`, which does not exist
- **WHEN** the vault is indexed
- **THEN** an `evidence` edge waits with text `Future invoice`
- **AND WHEN** a source titled `Future invoice` is created and links are resolved
- **THEN** the edge binds

#### Scenario: A bare value in an old file is a frontmatter reference

- **GIVEN** an old person file with `employer: ["Acme"]` and one company Acme
- **WHEN** the vault is indexed
- **THEN** an `employer` edge with `origin="frontmatter_ref"` is bound to Acme
