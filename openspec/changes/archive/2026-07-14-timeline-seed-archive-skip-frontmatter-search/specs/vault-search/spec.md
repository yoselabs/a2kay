# vault-search

## MODIFIED Requirements

### Requirement: Search-joinable index entries

The system SHALL chunk each entity into retrievable units, skipping `*.distilled.md` overlays and
any file under a top-level `Archive/` folder, and record for each chunk the source `file`, starting
`line`, and owning `node_uri`. In addition to **body** chunks, the system SHALL index selected
**frontmatter** as its own chunks:

- **one chunk per reified `statement`** — its text is the statement's `content`, and its
  `node_uri` is the statement node's URI computed from files via `statement_uri(subject_uri,
  content)` (the same function the graph indexer uses), so a statement hit joins to the graph's
  reified statement node;
- **the entity's `title` and each `alias`** — indexed as chunk text carrying the entity's own
  `node_uri`, so identity strings are keyword- and vector-matchable.

The statement-frontmatter parse SHALL be shared with the graph indexer (one parse rule, not two).
A search hit SHALL be joinable to its graph node via `node_uri`, so callers can fetch
backlinks/containment for a result. These frontmatter chunks SHALL be produced on both the full
rebuild and the incremental per-file update path, so an a2kay-written entity's statements are
immediately searchable.

#### Scenario: A hit resolves to a graph node

- **GIVEN** an indexed entity that exists as a graph node
- **WHEN** a `search` result references one of its body chunks
- **THEN** the hit's `node_uri` matches that entity's graph node URI

#### Scenario: Statement content is searchable and joins to its statement node

- **GIVEN** an entity whose frontmatter carries a statement with `content` "Robin's employer is Acme"
- **WHEN** the search index is built and `search(query="Robin employer Acme")` is called
- **THEN** a hit is returned whose `node_uri` equals `statement_uri(<entity node_uri>, "Robin's employer is Acme")`

#### Scenario: Title and aliases are searchable

- **GIVEN** a company entity with `title: Acme` and `aliases: ["Acme Co", "AC"]`
- **WHEN** the search index is built
- **THEN** a query for `Acme Co` returns that entity via a frontmatter chunk carrying the entity's node_uri

#### Scenario: Distilled overlays are not searchable

- **GIVEN** a vault containing a `*.distilled.md` overlay
- **WHEN** the search index is built
- **THEN** no chunk originates from the distilled overlay

#### Scenario: Archive content is not searchable

- **GIVEN** a Markdown file under a top-level `Archive/` folder
- **WHEN** the search index is built
- **THEN** no chunk originates from it
