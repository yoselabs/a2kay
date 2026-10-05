## MODIFIED Requirements

### Requirement: Agent-facing hybrid search verb

The system SHALL let an agent search the vault's text through `find(text=…)` (graph-index:
the MCP tool `find`), and SHALL keep the `search(query, limit=8, kinds?, mode="hybrid")` verb
for the CLI (`a2kay search search`) and the job spoke only, never on MCP.

With `text`, `find` SHALL return a page of **entities**, at most one row per entity, and a
`total`. Each row SHALL carry `ref` (`type/id`), `type`, `id`, `title`, `match`, `snippet` (the
window around the first matched term in the entity's best chunk) and, for a `text` match,
`hits`; and nothing that names storage or a fused rank: no `file`, `line`, `path`, `node_uri`
or `score`. `find` has no `mode`. Chunks are ranked individually and then grouped by owning
entity; a chunk owned by a derived statement node SHALL count for the statement's subject
entity; content with no owning entity SHALL NOT be returned. `type` (one kind or a list) and
every other `find` filter SHALL narrow the candidate entities before ranking, in every tier.

The text SHALL be parsed into words and exact terms. An exact term is an identifier (a token
holding a digit or an inner `/`, `-`, `_`, `.` or `:`) or a double-quoted phrase, and SHALL
match only whole, at word boundaries, as `grep -w` would. Rows SHALL come in three tiers, in
this order, each labelled by `match`:

- `name`: the text is the entity's ref, id, title or one of its aliases; then, for a text of
  three characters or more, the entities whose title or an alias starts with it, ignoring case,
  after every exact name — served from the graph index, so it answers before the search index
  is built;
- `text`: every word and every exact term occurs somewhere in the entity, across its chunks;
  `hits` counts the matching chunks; the tier SHALL be ordered by reciprocal-rank fusion of
  its keyword rank and its dense rank computed over that tier only;
- `related`: keyword (any word) and dense similarity, offered only when the text has no
  `name` and no `text` row, never for a text made only of exact terms, and never when `order`
  is given.

`total` SHALL count the `name` and `text` entities exactly, however many `limit` keeps, and
SHALL NOT count `related`. No per-leg candidate cap SHALL bound the `text` tier. A text made
only of exact terms SHALL NOT load the embedding model. The dense rank SHALL use only chunks
that already carry an embedding; while no chunk carries one, the system SHALL NOT load the
model for the query, the `text` tier SHALL keep its keyword order, and `related` SHALL be the
keyword leg alone.

The spoke and CLI `search` SHALL return the same entities, one hit per entity named by `ref`,
with `score`; with `mode="lex"` it SHALL rank by the keyword leg alone with any word matching,
without `match` or `total`, and SHALL NOT load the embedding model, including when the search
index is cold and must be built first. The evidence-matching job uses it.

#### Scenario: Hybrid search returns the canonical document first

- **GIVEN** a vault indexed for search containing a note about optimistic concurrency
- **WHEN** `find(text="optimistic concurrency if_version")` is called
- **THEN** the top row's `ref` is that note's `type/id`, with its title and a snippet
- **AND** the row has no `score`, `file`, `line` or `node_uri`

#### Scenario: Exact-term query is served by the keyword leg

- **GIVEN** an indexed vault
- **WHEN** `find(text=…)` is called with a rare exact token that appears verbatim in one chunk
- **THEN** that chunk's entity is returned (the keyword leg contributes it even if the dense leg ranks it low)

#### Scenario: An entity with many matching chunks is one row

- **GIVEN** a note whose body matches the text in five chunks
- **WHEN** `find(text=…, limit=3)` is called
- **THEN** the note appears once, and the other two rows are other entities

#### Scenario: Markdown that is no entity is not returned

- **GIVEN** a markdown file that matches no kind and contains the word "zephyrine"
- **WHEN** `find(text="zephyrine")` is called
- **THEN** no row is returned for it

#### Scenario: Kinds narrow both legs

- **GIVEN** a statement mentioning "Acme" and a project titled "Acme"
- **WHEN** `find(text="Acme", type="statement")` is called
- **THEN** every row has `type` `statement`, and the project titled "Acme" is not returned as a `name` row

#### Scenario: A cold keyword search never loads the model

- **GIVEN** a vault whose search index has never been built
- **WHEN** `find(text="R189")` is called
- **THEN** the index is built and rows are returned without loading the embedding model

#### Scenario: A cold keyword search on the spoke never loads the model

- **GIVEN** a vault whose search index has never been built
- **WHEN** a job calls `ctx.search("Acme supported", kinds=["claim"], mode="lex")` over the spoke
- **THEN** the index is built, the hits carry `ref` and `score`, one per entity, and the embedding model is not loaded

#### Scenario: Unembedded chunks are skipped by the dense leg only

- **GIVEN** an index where some chunks have no embedding yet
- **WHEN** a word `find(text=…)` runs
- **THEN** the dense leg ranks none of those chunks and the keyword leg can still return them

#### Scenario: An id matches whole and never a look-alike

- **GIVEN** research `326` whose body says `R189 notes` and a project whose body lists `rs1805009 AG`
- **WHEN** `find(text="R189")` is called
- **THEN** research `326` is a `text` row and the project is not returned
- **AND** the embedding model is not loaded

#### Scenario: A month matches its days and not another month

- **GIVEN** research `326` mentioning `2026-09-14` and research `189` mentioning `2026-07`
- **WHEN** `find(text="2026-09")` is called
- **THEN** research `326` is returned and research `189` is not

#### Scenario: Every word must occur in the entity, not in one chunk

- **GIVEN** research `326` says "Fabrikam" in one section and "supported" in another, and no other entity says both
- **WHEN** `find(text="Fabrikam supported")` is called
- **THEN** research `326` is the only `text` row

#### Scenario: One hit per entity, counted exactly

- **GIVEN** thirty calls that each say "a routine sync; Northwind came up once" and one call with five sections about "Tailspin pricing"
- **WHEN** `find(text="Northwind routine", limit=3)` and `find(text="Tailspin pricing")` are called
- **THEN** the first returns three rows with `total` thirty
- **AND** the second returns the Tailspin call once, with `hits` at least five

#### Scenario: A ref or alias is a name hit, first

- **GIVEN** research `326` with alias `R189`, research `189`, and research `400` whose body mentions `R189`
- **WHEN** `find(text="r189")` is called
- **THEN** research `326` comes first with `match` `name`, then research `400` with `match` `text`, and `total` is two
- **AND** research `189` is not returned

#### Scenario: A title prefix is a name hit after the exact ones

- **GIVEN** a project titled "Acme" and a project titled "Acme Rollout"
- **WHEN** `find(text="acme")` is called
- **THEN** the "Acme" project is the first row and the "Acme Rollout" project comes after it, both `match` `name`
- **AND** `find(text="ac")` returns no `name` row for either

#### Scenario: Related answers only when nothing else does

- **WHEN** `find(text="Fabrikam")` has a `text` row
- **THEN** no row has `match` `related`
- **WHEN** a word text matches no name and no text
- **THEN** its rows are labelled `related` and `total` is zero

#### Scenario: A word query before any embedding keeps its tiers

- **GIVEN** a built search index with no chunk embedded yet
- **WHEN** `find(text="Fabrikam")` is called
- **THEN** the entity that says "Fabrikam" is a `text` row and the embedding model is not loaded

### Requirement: Search-joinable index entries

The system SHALL chunk each entity into retrievable units, skipping `*.distilled.md` overlays
and any file under a top-level `Archive/` folder, and record for each chunk its owning entity.
Where a chunk sits in its source (file, line) MAY be recorded for indexing but SHALL NOT reach
a `find` row or a `search` hit. In addition to **body** chunks, the system SHALL index selected
**frontmatter** as its own chunks:

- **one chunk per reified `statement`** — its text is the statement's `content`, owned by the
  statement node computed with the same function the graph indexer uses, whose subject entity
  is the row's `ref`;
- **the entity's `title` and each `alias`** — indexed as chunk text owned by the entity itself,
  so identity strings are keyword- and vector-matchable.

The statement-frontmatter parse SHALL be shared with the graph indexer (one parse rule, not
two). These frontmatter chunks SHALL be produced on both the full rebuild and the incremental
per-file update path, so an a2kay-written entity's statements are immediately searchable.

#### Scenario: A hit resolves to a graph node

- **GIVEN** an indexed entity that exists as a graph node
- **WHEN** a `find(text=…)` row comes from one of its body chunks
- **THEN** the row's `ref` is that entity's `type/id`, and `read(ref)` returns it

#### Scenario: Statement content is searchable and joins to its statement node

- **GIVEN** a person `12` whose frontmatter carries a statement with `content` "Robin's employer is Acme"
- **WHEN** the search index is built and `find(text="Robin employer Acme")` is called
- **THEN** the chunk is owned by the statement node computed from `person/12` and that content
- **AND** the row is returned with `ref="person/12"` and the statement text in its snippet

#### Scenario: Title and aliases are searchable

- **GIVEN** a company entity with `title: Acme` and `aliases: ["Acme Co", "AC"]`
- **WHEN** the search index is built
- **THEN** `find(text="Acme Co")` returns that entity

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
a2kay's own verbs: each `create`, `update` (including one that changes `parent`) and `delete`
SHALL incrementally update the search index for what it touched, so an agent's own edits are
immediately searchable without a full reindex. (Out-of-band edits remain a reconcile/reindex
concern.)

#### Scenario: A created entity is immediately searchable

- **WHEN** `create` writes a new entity with distinctive content
- **THEN** a subsequent `find(text=…)` for that content returns the new entity without a manual reindex

#### Scenario: A deleted entity stops appearing in search

- **WHEN** `delete` removes an entity
- **THEN** a subsequent `find(text=…)` for its former content no longer returns it

#### Scenario: A moved entity is searchable at its new path

- **WHEN** `update(ref=…, parent=…)` places an entity under a new parent
- **THEN** a subsequent `find(text=…)` returns it once, under the same `ref`
