# vault-search Specification

## Purpose
Agent-facing hybrid search over the vault — lexical and vector in one verb — backed by a native, self-contained index that needs no external service. Index entries are search-joinable, so a search result can be joined against the graph rather than being a dead end. Reindex rebuilds search alongside the graph, per-file incremental reindex keeps it fresh on a2kay writes, and vector search does not depend on a persisted HNSW index. The embedding backend is substrate and lives in the neutral `anyembed` package, surfacing its `(model_id, dim)` state so a dimension change is detectable rather than silently wrong.

## Requirements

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

### Requirement: Native, self-contained search index

The system SHALL compute embeddings locally (a bundled transformer model) and store the search index in its own derived-data SQLite file (`search.sqlite`, WAL mode), ranking the dense leg by `sqlite-vec`'s `vec_distance_cosine` in a full scan (no ANN index) and the keyword leg by an FTS5 full-text index (BM25). Search MUST NOT require any external process, host configuration, network access at query time, or embedding API. The bundled embedding model and the `sqlite-vec` extension MUST be loadable offline; if either asset is missing the system SHALL fail loud with a clear message rather than attempt a network fetch.

#### Scenario: Search works with no network and no external service

- **GIVEN** a built search index and no network access
- **WHEN** `search(query=...)` is called
- **THEN** results are returned using only the in-process model and the local SQLite index

#### Scenario: A Python that cannot load extensions fails loud

- **GIVEN** a `sqlite3` module that refuses to load `sqlite-vec`
- **WHEN** the search store is opened
- **THEN** it raises `SearchAssetMissingError` naming the `sqlite_vec` asset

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

### Requirement: Reindex rebuilds the search index alongside the graph

The system SHALL, on `admin.reindex`, (re)build the search index in the same vault walk that rebuilds the graph index, so the two stay consistent from one pass, and SHALL embed every chunk before the reindex returns. The search index build MUST be idempotent (re-running yields the same index). The search index SHALL record that it is built with a marker naming the embedding model, its dimension and the index schema version; an index whose marker is absent or different SHALL be treated as cold. A cold index SHALL be built by the `search` verb or by the serve warm service, never by counting rows, and building it on a read SHALL NOT re-derive the graph.

#### Scenario: Reindex makes new content searchable

- **GIVEN** a vault with a newly added document not yet in the search index
- **WHEN** `admin.reindex` is run
- **THEN** a subsequent `search` for that document's content returns it

#### Scenario: Idempotent rebuild

- **WHEN** `admin.reindex` is run twice with no vault changes
- **THEN** the second run produces a search index equivalent to the first (same chunks, same retrievability)

#### Scenario: A cold search builds search only

- **GIVEN** a cold search index
- **WHEN** `search` is called
- **THEN** the search index is built and the graph is not rebuilt

#### Scenario: An empty vault builds once

- **GIVEN** a vault with nothing to index
- **WHEN** `search` is called twice
- **THEN** the index is built on the first call only

#### Scenario: A different model or dimension forces a rebuild

- **GIVEN** a search index whose built marker names a different model, dimension or schema version
- **WHEN** the index is next ensured
- **THEN** it is rebuilt

#### Scenario: Writes before the first search are searchable

- **GIVEN** a cold index, a file already on disk, and an entity created through a2kay
- **WHEN** the first `search` runs
- **THEN** both are returned

### Requirement: Incremental per-file search reindex

The system SHALL support updating the search index for a single file without rebuilding the whole index: replacing (or removing) only that file's chunks. The delete of the file's old chunks, the insert of its new ones and the keyword-index entries for both SHALL commit in one transaction, so the next keyword read reflects the change with no further work, and a write that fails or is killed part-way leaves the file's previous chunks in place. An updated chunk SHALL be written without an embedding; embedding it is background work and MUST NOT run inside the write. A full rebuild (`admin.reindex`) remains available but MUST NOT be required to reflect a single-file change. While the index is cold, an incremental update SHALL do nothing, because the build reads the file from disk.

#### Scenario: Updating one file does not rebuild the whole index

- **GIVEN** a built search index over many files
- **WHEN** one file is incrementally updated
- **THEN** that file's new content is searchable and unrelated files' chunks are unchanged (no full re-embed)

#### Scenario: Removing a file drops only its chunks

- **GIVEN** a built search index
- **WHEN** a file is removed from the index
- **THEN** querying its former content no longer returns that file, and other files remain searchable

#### Scenario: Keyword leg stays fresh after an incremental edit

- **GIVEN** a built search index
- **WHEN** a file is incrementally updated with a new rare term
- **THEN** a keyword (BM25) search for that term returns the updated file, and no keyword-index rebuild runs on that read

#### Scenario: A failed update keeps the file's previous chunks

- **GIVEN** a built search index holding file `a.md`
- **WHEN** an update of `a.md` fails after its old chunks were deleted
- **THEN** the transaction rolls back and `a.md`'s previous content is still searchable

#### Scenario: A write never loads the model

- **GIVEN** a built search index and an embedding model that cannot load
- **WHEN** `entity.create` writes a new entity
- **THEN** the create succeeds, its chunks exist without embeddings, and a later embedding pass fills them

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

### Requirement: Vector search does not depend on a persisted HNSW index

The search index SHALL rank vector similarity by a direct cosine scan over the stored vectors and SHALL NOT create, persist, or depend on an HNSW or other approximate-nearest-neighbour index (no `vec0` table). This keeps the dense leg exact and leaves nothing beyond the chunk rows to corrupt on an unclean shutdown.

#### Scenario: a built index contains no HNSW index

- **WHEN** the search index is built
- **THEN** no virtual table other than the FTS5 keyword index exists in the search file

#### Scenario: vector search still returns ranked results

- **WHEN** a vector query runs against the built index
- **THEN** it returns chunks ranked by cosine similarity, without relying on an ANN index

### Requirement: the embedding backend lives in the substrate-neutral anyembed package

The local embedding mechanism SHALL live in the `anyembed` package (an `Embedder` interface + a
`LocalEmbedder` transformers/BGE backend), which SHALL NOT depend on a2kay, a2kit, or a2effect and
SHALL own the heavy embedding dependencies (`torch`, `transformers`, `numpy`). a2kay SHALL consume it
through a seam that owns the model *choice* (`MODEL_NAME`/`EMBED_DIM`/the BGE query prefix) and
translates `anyembed`'s `AnyEmbedError` into a2kay's `SearchAssetMissingError` (fail loud on a missing
baked model, never a request-path download).

#### Scenario: the package carries no host coupling and owns the heavy deps

- **WHEN** the `anyembed` package source is inspected
- **THEN** it imports no `a2kay`, `a2kit`, or `a2effect` module
- **AND** `torch`/`transformers`/`numpy` are declared by the package, not by a2kay

#### Scenario: a2kay translates a missing model at the seam

- **WHEN** the baked embedding model cannot be loaded offline
- **THEN** `anyembed` raises `AnyEmbedError`
- **AND** a2kay's `embed_documents`/`embed_query` surface it as `SearchAssetMissingError`

### Requirement: the embedder surfaces its (model_id, dim) state

The embedder SHALL surface its model identity and vector dimension as `(model_id, dim)`. The search
index SHALL store each vector as `dim` float32 values and SHALL name the model and dimension in its
built marker, so a change of model or dimension is a detectable, rebuild-triggering change rather
than a silent mixing of incompatible vectors.

#### Scenario: dimension drives the index schema

- **WHEN** the search index is built and embedded
- **THEN** each stored vector holds the embedder's `dim` float32 values
- **AND** the embedded document and query vectors are that same length

### Requirement: The search index warms in the background under serve

Under `serve`, the system SHALL run a search-warm service that builds a cold search index and then embeds every chunk that has no embedding, continuing for the process lifetime so chunks written later are embedded too. The service MUST NOT delay the MCP handshake: the serve lifespan SHALL NOT wait for it before accepting calls. It SHALL embed in small batches without holding the write guard while the model loads or vectors are computed, so writes interleave. On shutdown it SHALL finish any in-flight thread before the search store is closed.

#### Scenario: Serve is ready before the index is

- **WHEN** the serve lifespan starts on a vault with a cold search index
- **THEN** the lifespan yields before the index build has finished

#### Scenario: The warm service leaves a built, embedded index

- **GIVEN** the warm service has run on a cold vault
- **WHEN** it reaches an idle pass
- **THEN** the built marker is set, no chunk lacks an embedding, and the next `search` builds nothing

### Requirement: A cold search does not block other calls

A `search` that must build the index SHALL run the build off the event loop, under the write guard, in one database transaction, so concurrent calls keep being served and concurrent readers see either the previous index or the complete new one.

#### Scenario: Another verb completes during a cold build

- **GIVEN** a cold search index whose build is in progress
- **WHEN** a cheap read verb is called concurrently
- **THEN** it completes before the build does

### Requirement: The keyword index keeps digits and rebuilds itself on a tokenizer change

The keyword (BM25) index SHALL keep digits in its tokens, so `R189`, `C22` and `2026` are terms, while keeping English stemming for prose and dropping English stopwords from a query. The index SHALL read `ё` as `е` (and `Ё` as `Е`) on both the index side and the query side, so either spelling finds the other. A query's terms SHALL be cut, case-folded and stripped of diacritics exactly as the index cuts its text. The index's built marker SHALL name the tokenizer configuration, the fold included; an index built under another configuration SHALL be cold, and the cold path SHALL rebuild it. No read SHALL rebuild the keyword index.

#### Scenario: An index from before the change is rebuilt on first read

- **GIVEN** a search index whose built marker names a different tokenizer
- **WHEN** `search(query="R189")` runs
- **THEN** the index is cold and is rebuilt by the cold path, and research `326`, which mentions `R189`, is returned

#### Scenario: Ids and dates are whole terms

- **GIVEN** an entity whose body says `Ticket R189 filed 2026-09-14`
- **WHEN** `find(text="R189")` or `find(text="2026-09-14")` is called
- **THEN** that entity is a `text` row

#### Scenario: Either spelling of ё finds the other

- **GIVEN** one note that says `ёлка` and another that says `елка`
- **WHEN** the text `ёлка`, `елка` or `ЁЛКА` is searched
- **THEN** both notes match
- **AND** a quoted phrase holding either spelling matches the note that holds that phrase

#### Scenario: A Russian word with й finds itself

- **GIVEN** a note that says `мой ёж`
- **WHEN** the text `мой` is searched
- **THEN** that note matches

### Requirement: Readers are not blocked by a write

A connection to the search index other than the writer — in the same process or another — SHALL open and read while a write transaction is in flight, and SHALL see the last committed index, never a half-written one.

#### Scenario: Another connection reads during a write

- **GIVEN** a built search index and a write transaction that has deleted a file's chunks but not committed
- **WHEN** another connection searches for that file's content
- **THEN** it returns the file, as of the last commit, without waiting for the write

#### Scenario: Another process reads during a write

- **GIVEN** a built search index and an open write transaction in this process
- **WHEN** a separate process opens the index file and runs a keyword query
- **THEN** it returns the last committed results

### Requirement: The any-word query uses the rarest terms of a long text

A `mode="lex"` search and the related tier's keyword leg SHALL query with at most the 25 terms of their text that are rarest in the index (fewest chunks containing the term's stem), dropping terms the index does not hold. A text of 25 terms or fewer SHALL be queried whole.

#### Scenario: A long document queries with its rarest terms

- **GIVEN** a built index and a 90-term document text in which `zephyrine` occurs in one chunk
- **WHEN** `search(text, mode="lex")` runs
- **THEN** the keyword query holds at most 25 terms, `zephyrine` among them, and the chunk holding `zephyrine` is a hit

### Requirement: Whole-word matching holds in every script

An exact term SHALL match whole, as `grep -w` would, where a word character is a letter or digit of any script and `_` separates. The snippet SHALL open at a match that is a whole word (an exact term) or at a word start (a word).

#### Scenario: A Cyrillic exact term never matches inside a longer word

- **GIVEN** a note whose body mentions `Москвач` early and `Москва-сити` later
- **WHEN** the text `"Москва"` is searched
- **THEN** that note matches, a note that only mentions `Москвач` does not, and the snippet shows `Москва-сити`, not `Москвач`
