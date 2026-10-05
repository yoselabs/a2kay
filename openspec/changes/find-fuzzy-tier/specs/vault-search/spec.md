## MODIFIED Requirements

### Requirement: Agent-facing hybrid search verb

The system SHALL let an agent search the vault's text through `find(text=…)` (graph-index:
the MCP tool `find`), and SHALL keep the `search(query, limit=8, kinds?, mode="hybrid")` verb
for the CLI (`a2kay search search`) and the job spoke only, never on MCP.

With `text`, `find` SHALL return a page of **entities**, at most one row per entity, and a
`total`. Each row SHALL carry `ref` (`type/id`), `type`, `id`, `title`, `match`, for a `text`
match `hits`, and, for a `text` or `related` row, `passages` — at most two of the entity's best
chunks, the second only when it opens another section, each `{section, text}`: `section` the
id `read(ref, section)` opens on that chunk (a heading slug deduped as `read` dedupes it, or
`lines:A-B` outside any heading; absent for a frontmatter statement), `text` at most 160
characters around the first matched term, leaving out the headings the chunk opens with — and,
on the first ten rows of a page, `related`: at most three entities linked to the row, each
`{ref, title, type, edge, dir}` (`dir` `out` when the row's edge points at it, `in` when its
edge points at the row), those also in the page first, then declared links and containment,
then body mentions; and nothing that names storage or a fused rank: no `file`, `line`, `path`, `node_uri`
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
- `related`: entities only similar to the text, filling the page after the `name` and `text`
  rows; never for a text made only of exact terms, never when `order` is given, and not after
  the matches of a one-word text (a lookup: "Fabrikam" lists what says Fabrikam). Ranked by
  reciprocal-rank fusion of, per phrasing, a keyword (any word) leg and a dense leg (the first
  phrasing weighing twice each other), plus the graph leg ("A question that names an entity
  reaches its neighbourhood"); then reordered by the reranker ("The related tier is reranked").

`total` SHALL count the `name` and `text` entities exactly, however many `limit` keeps, and
SHALL NOT count `related`. No per-leg candidate cap SHALL bound the `text` tier. A text made
only of exact terms SHALL NOT load the embedding model. The dense rank SHALL use only chunks
that already carry an embedding; while no chunk carries one, the system SHALL NOT load the
model for the query, the `text` tier SHALL keep its keyword order, and `related` SHALL be the
keyword leg alone. When `text` is a list, its first phrasing alone SHALL decide the `name` and
`text` tiers and `total`; every phrasing feeds the `related` tier; blank and repeated phrasings
SHALL be dropped and the cursor SHALL be bound to the whole list.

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

#### Scenario: Related fills the page after the exact rows

- **GIVEN** a note that says "connection pool" and one that says only "pool"
- **WHEN** `find(text="connection pool")` is called
- **THEN** the first is a `text` row, the second a later `related` row, and `total` is 1

#### Scenario: Related answers only when nothing else does

- **WHEN** a word text matches no name and no text
- **THEN** its rows are labelled `related` and `total` is zero

#### Scenario: A row shows passages and its neighbours

- **GIVEN** a decision inside project `Checkout` whose section "Pool sizing" says "the connection pool holds twenty"
- **WHEN** `find(text="connection pool")` is called
- **THEN** its row's first passage has `section` `pool-sizing`, which `read(ref, section="pool-sizing")` opens
- **AND** its `related` names the project with `edge` `contained_in` and `dir` `out`
- **AND** the project's own row names the decision with `edge` `contained_in` and `dir` `in`

#### Scenario: A page stays lean

- **GIVEN** an entity whose matching chunks all sit in one section that opens with a heading
- **WHEN** `find(text=…)` returns it
- **THEN** its row has one passage, without that heading, of at most 160 characters
- **AND** rows past the tenth carry no `related`

#### Scenario: A word query before any embedding keeps its tiers

- **GIVEN** a built search index with no chunk embedded yet
- **WHEN** `find(text="Fabrikam")` is called
- **THEN** the entity that says "Fabrikam" is a `text` row and the embedding model is not loaded

### Requirement: the embedding backend lives in the substrate-neutral anyembed package

The local embedding mechanism SHALL be the shape of the `anyembed` package (an `Embedder` interface,
a `LocalEmbedder` transformers backend and a `LlamaCppEmbedder` GGUF backend on `llama.cpp`), which
SHALL NOT depend on a2kay, a2kit, or a2effect. a2kay SHALL embed with `bge-m3` as the GGUF Q8_0 file
(`ggml-org/bge-m3-Q8_0-GGUF`) on `llama.cpp`, GPU-offloaded where the build has one (Metal), with CLS
pooling and L2 normalization for documents and queries alike and no query instruction; its model id
names the quantization (`ggml-org/bge-m3-q8_0`). Until the shelf tags `anyembed` v0.2.0, a2kay SHALL
hold a verbatim copy of `LlamaCppEmbedder` and `EmbeddingCache` and SHALL drop it for the tagged
package. a2kay SHALL consume it through a seam that owns the model *choice* (`MODEL_NAME`/`EMBED_DIM`)
and translates `AnyEmbedError` into a2kay's `SearchAssetMissingError` (fail loud on a missing baked
model, never a request-path download). A loaded model SHALL be freed before interpreter teardown, so
a process that embedded exits cleanly.

#### Scenario: the package carries no host coupling and owns the heavy deps

- **WHEN** the `anyembed` package source (or a2kay's copy of it) is inspected
- **THEN** it imports no `a2kay`, `a2kit`, or `a2effect` module
- **AND** each backend's dependencies (`torch`/`transformers`/`numpy`; `llama-cpp-python` in the `[llamacpp]` extra) are declared by the package; a2kay declares `llama-cpp-python` itself only while it holds the copy

#### Scenario: a2kay translates a missing model at the seam

- **WHEN** the baked embedding model cannot be loaded offline
- **THEN** the embedder raises `AnyEmbedError`
- **AND** a2kay's `embed_documents`/`embed_query` surface it as `SearchAssetMissingError`

#### Scenario: documents and queries share one encoding

- **WHEN** the same text is embedded as a document and as a query
- **THEN** the two vectors are the same unit vector

### Requirement: The search index warms in the background under serve

Under `serve`, the system SHALL run a search-warm service that builds a cold search index and then embeds every chunk that has no embedding, continuing for the process lifetime so chunks written later are embedded too. It SHALL embed entities first, then calls, then artifacts, then markdown no kind places, so the `related` tier serves the entities while documents are still being embedded. Each chunk SHALL be embedded under its context header (kind · title · parent title · heading path). The service MUST NOT delay the MCP handshake: the serve lifespan SHALL NOT wait for it before accepting calls. It SHALL embed in small batches without holding the write guard while the model loads or vectors are computed, so writes interleave. On shutdown it SHALL finish any in-flight thread before the search store is closed.

#### Scenario: Serve is ready before the index is

- **WHEN** the serve lifespan starts on a vault with a cold search index
- **THEN** the lifespan yields before the index build has finished

#### Scenario: The warm service leaves a built, embedded index

- **GIVEN** the warm service has run on a cold vault
- **WHEN** it reaches an idle pass
- **THEN** the built marker is set, no chunk lacks an embedding, and the next `search` builds nothing

#### Scenario: Entities are embedded before documents

- **GIVEN** a built index holding chunks of a note, a call, an artifact and markdown no kind places, none embedded
- **WHEN** the pending chunks are listed
- **THEN** the note's come first, then the call's, then the artifact's, then the markdown's

## ADDED Requirements

### Requirement: The related tier is reranked

The `related` tier SHALL be reordered by a local cross-encoder reranker (`BAAI/bge-reranker-v2-m3`)
that reads the first phrasing with up to two best chunks of each of the top 30 fused entities,
each chunk under its context header (kind · title · parent title · heading path); an entity's
score is its best chunk's, and its passages are shown in the reranker's order. Entities past the
top 30 SHALL follow in fused order. The reranker SHALL load offline, lazily, and only for a text
that has a `related` tier, on the GPU when there is one (MPS), else the CPU; a missing model SHALL
fail loud as `SearchAssetMissingError` naming the `rerank_model` asset. A text made only of exact
terms SHALL NOT load it. The model call SHALL run off the event loop, one call at a time, so other
verbs are served while it runs; the candidates are read before it.

#### Scenario: The reranker decides the related order

- **GIVEN** two notes that both say "stripes", one about a zebra
- **WHEN** `find(text="animal stripes")` is called with a reranker that prefers the zebra
- **THEN** the zebra note is the first `related` row

#### Scenario: Another verb completes while the reranker runs

- **GIVEN** a `find(text=…)` whose reranker call is in progress
- **WHEN** a cheap read verb is called concurrently
- **THEN** it completes before the `find` does

#### Scenario: An identifier never loads the reranker

- **WHEN** `find(text="R-204")` is called
- **THEN** every row is a `name` or `text` row and the reranker is not loaded

### Requirement: A question that names an entity reaches its neighbourhood

The `related` tier SHALL include a graph leg. Every one-to-three word span of the text that is an
entity's name (ref, id, title or alias, ignoring case, a possessive `'s` dropped), and every
capitalised word of three letters or more that is the first word of a title, SHALL seed a two-step
personalized PageRank over every edge in both directions (a body mention weighing half). When the
text names a kind (singular or plural), the reached entities of the first kind named, other than
the seeds, are the leg's answers. The leg SHALL be fused into the `related` tier as one more rank,
and its answers SHALL gain a fixed amount after the rerank, all alike. A text that names no entity
has no graph leg.

#### Scenario: A question about what a person owns finds the owned decisions

- **GIVEN** person Robin Vale, a project whose body names Robin, a decision inside it, and a decision in another project
- **WHEN** `find(text="decisions in projects Robin owns")` is called
- **THEN** the first decision in the rows is the one inside Robin's project

#### Scenario: A question that names nothing has no graph leg

- **WHEN** `find(text="what did we decide about caching")` is called
- **THEN** the graph leg is empty

### Requirement: Embeddings outlive the index

The system SHALL keep every computed vector in an embedding cache — its own SQLite file
(`embed-cache.sqlite`) beside `search.sqlite`, never dropped or rebuilt with the index — keyed by the
model id and the hash of the exact text embedded (context header included). Embedding a chunk SHALL
read its vector from the cache when one is there and compute (and store) it otherwise. The cache SHALL
be bounded: past a row cap the least recently used rows are evicted, and once the first full
embedding pass after a build drains, the rows that pass did not use are pruned. A damaged or
unreadable cache file is derived data and SHALL be set aside like the index.

#### Scenario: A rebuilt index embeds nothing it embedded before

- **GIVEN** a built and embedded index
- **WHEN** the index is rebuilt (or a fresh `search.sqlite` is built beside the same cache) and embedded again
- **THEN** no vector is computed and every chunk has the vector it had

#### Scenario: A full pass prunes what the vault no longer has

- **GIVEN** a built and embedded index
- **WHEN** a file is deleted and the index is rebuilt and embedded
- **THEN** the cache no longer holds that file's vectors, and holds every other
