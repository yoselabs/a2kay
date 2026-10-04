## MODIFIED Requirements

### Requirement: Agent-facing hybrid search verb

The system SHALL expose a `search(query, limit=8)` tool on MCP (`a2kay search search` on the
CLI). It SHALL perform hybrid retrieval — keyword (BM25) and dense semantic (vector cosine) —
fused into a single ranking, and return a page of **entities**. Each hit SHALL carry `ref`
(`type/id`), `type`, `title`, `snippet` (the best-matching chunk's text), and `score`, and
nothing that names storage: no `file`, `line`, `path` or `node_uri`. Chunks are ranked
individually and then grouped by owning entity; an entity SHALL appear at most once, at the rank
of its best chunk, and `limit` counts entities. A chunk owned by a derived statement node SHALL
count for the statement's subject entity. Content with no owning entity SHALL NOT be returned.
The reserved `scope` parameter is removed until it filters something.

#### Scenario: Hybrid search returns the canonical document first

- **GIVEN** a vault indexed for search containing a note about optimistic concurrency
- **WHEN** `search(query="optimistic concurrency if_version")` is called
- **THEN** the top hit's `ref` is that note's `type/id`, with its title, a snippet and a `score`

#### Scenario: Exact-term query is served by the keyword leg

- **GIVEN** an indexed vault
- **WHEN** `search` is called with a rare exact token that appears verbatim in one chunk
- **THEN** that chunk's entity appears in the results (BM25 leg contributes it even if the dense leg ranks it low)

#### Scenario: An entity with many matching chunks is one hit

- **GIVEN** a note whose body matches the query in five chunks
- **WHEN** `search` is called with `limit=3`
- **THEN** the note appears once, and the other two hits are other entities

#### Scenario: Markdown that is no entity is not returned

- **GIVEN** a markdown file that matches no kind and contains the word "zephyrine"
- **WHEN** `search(query="zephyrine")` is called
- **THEN** no hit is returned for it

#### Scenario: Kinds narrow both legs

- **GIVEN** a statement mentioning "Acme" and a project titled "Acme"
- **WHEN** `search(query="Acme", kinds=["statement"], mode="lex")` is called
- **THEN** every hit has `type` `statement`

#### Scenario: A cold keyword search never loads the model

- **GIVEN** a vault whose search index has never been built
- **WHEN** `search(query=..., mode="lex")` is called
- **THEN** the index is built and hits are returned without loading the embedding model

#### Scenario: Unembedded chunks are skipped by the dense leg only

- **GIVEN** an index where some chunks have no embedding yet
- **WHEN** a hybrid `search` runs
- **THEN** the dense leg ranks none of those chunks and the keyword leg can still return them

#### Scenario: An id matches whole and never a look-alike

- **GIVEN** research `326` whose body says `R189 notes` and a project whose body lists `rs1805009 AG`
- **WHEN** `search(query="R189")` is called
- **THEN** research `326` is a `text` hit and the project is not returned
- **AND** the embedding model is not loaded

#### Scenario: A month matches its days and not another month

- **GIVEN** research `326` mentioning `2026-09-14` and research `189` mentioning `2026-07`
- **WHEN** `search(query="2026-09")` is called
- **THEN** research `326` is returned and research `189` is not

#### Scenario: Every word must occur in the entity, not in one chunk

- **GIVEN** research `326` says "Fabrikam" in one section and "supported" in another, and no other entity says both
- **WHEN** `search(query="Fabrikam supported")` is called
- **THEN** research `326` is the only `text` hit

#### Scenario: One hit per entity, counted exactly

- **GIVEN** thirty calls that each say "a routine sync; Northwind came up once" and one call with five sections about "Tailspin pricing"
- **WHEN** `search(query="Northwind routine", limit=3)` and `search(query="Tailspin pricing")` are called
- **THEN** the first returns three hits with `total` thirty
- **AND** the second returns the Tailspin call once, with `hits` at least five

#### Scenario: A ref or alias is a name hit, first

- **GIVEN** research `326` with alias `R189`, research `189`, and research `400` whose body mentions `R189`
- **WHEN** `search(query="r189")` is called
- **THEN** research `326` comes first with `match` `name`, then research `400` with `match` `text`, and `total` is two
- **AND** research `189` is not returned

#### Scenario: Related answers only when nothing else does

- **WHEN** `search(query="Fabrikam")` has a `text` hit
- **THEN** no hit has `match` `related`
- **WHEN** a word query matches no name and no text
- **THEN** its hits are labelled `related` and `total` is zero

#### Scenario: A word query before any embedding keeps its tiers

- **GIVEN** a built search index with no chunk embedded yet
- **WHEN** `search(query="Fabrikam")` is called
- **THEN** the entity that says "Fabrikam" is a `text` hit and the embedding model is not loaded

### Requirement: Search-joinable index entries

The system SHALL chunk each entity into retrievable units, skipping `*.distilled.md` overlays
and any file under a top-level `Archive/` folder, and record for each chunk its owning entity.
Where a chunk sits in its source (file, line) MAY be recorded for indexing but SHALL NOT reach
a search result. In addition to **body** chunks, the system SHALL index selected **frontmatter**
as its own chunks:

- **one chunk per reified `statement`** — its text is the statement's `content`, owned by the
  statement node computed with the same function the graph indexer uses, whose subject entity
  is the hit's `ref`;
- **the entity's `title` and each `alias`** — indexed as chunk text owned by the entity itself,
  so identity strings are keyword- and vector-matchable.

The statement-frontmatter parse SHALL be shared with the graph indexer (one parse rule, not
two). These frontmatter chunks SHALL be produced on both the full rebuild and the incremental
per-file update path, so an a2kay-written entity's statements are immediately searchable.

#### Scenario: A hit resolves to a graph node

- **GIVEN** an indexed entity that exists as a graph node
- **WHEN** a `search` result references one of its body chunks
- **THEN** the hit's `ref` is that entity's `type/id`, and `read(ref)` returns it

#### Scenario: Statement content is searchable and joins to its statement node

- **GIVEN** a person `12` whose frontmatter carries a statement with `content` "Robin's employer is Acme"
- **WHEN** the search index is built and `search(query="Robin employer Acme")` is called
- **THEN** the chunk is owned by the statement node computed from `person/12` and that content
- **AND** the hit is returned with `ref="person/12"` and the statement text as its snippet

#### Scenario: Title and aliases are searchable

- **GIVEN** a company entity with `title: Acme` and `aliases: ["Acme Co", "AC"]`
- **WHEN** the search index is built
- **THEN** a query for `Acme Co` returns that entity

#### Scenario: Distilled overlays are not searchable

- **GIVEN** a vault containing a `*.distilled.md` overlay
- **WHEN** the search index is built
- **THEN** no chunk originates from the distilled overlay

#### Scenario: Archive content is not searchable

- **GIVEN** a Markdown file under a top-level `Archive/` folder
- **WHEN** the search index is built
- **THEN** no chunk originates from it

### Requirement: Search index stays fresh on a2kay writes

The system SHALL keep the search index consistent with the vault for writes performed through
a2kay's own verbs: each `create`, `update`, `delete`, and `move` SHALL incrementally update the
search index for what it touched, so an agent's own edits are immediately searchable without a
full reindex. (Out-of-band edits remain a reconcile/reindex concern.)

#### Scenario: A created entity is immediately searchable

- **WHEN** `create` writes a new entity with distinctive content
- **THEN** a subsequent `search` for that content returns the new entity without a manual reindex

#### Scenario: A deleted entity stops appearing in search

- **WHEN** `delete` removes an entity
- **THEN** a subsequent `search` for its former content no longer returns it

#### Scenario: A moved entity is searchable at its new path

- **WHEN** `move` places an entity under a new parent
- **THEN** a subsequent `search` returns it once, under the same `ref`, and finds its content at the new location only
