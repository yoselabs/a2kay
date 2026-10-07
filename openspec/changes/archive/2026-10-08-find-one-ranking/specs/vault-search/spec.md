## MODIFIED Requirements

### Requirement: Agent-facing hybrid search verb

The system SHALL let an agent search the vault's text through `find(text=…)` (graph-index:
the MCP tool `find`), and SHALL keep the `search(query, limit=8, kinds?, mode="hybrid")` verb
for the CLI (`a2kay search search`) and the job spoke only, never on MCP.

With `text`, `find` SHALL return a page of **entities**, at most one row per entity, and a
`total`, and, when it carries `related` rows, `related`: their count. Each row SHALL carry `ref` (`type/id`), `type`, `id`, `title`, `match`, for a `text`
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
match only whole, at word boundaries, as `grep -w` would. Each row SHALL be labelled by `match`:

- `name`: the text is the entity's ref, id, title or one of its aliases; then, for a text of
  three characters or more, the entities whose title or an alias starts with it, ignoring case,
  after every exact name — served from the graph index, so it answers before the search index
  is built;
- `text`: every word and every exact term occurs somewhere in the entity, across its chunks;
  `hits` counts the matching chunks;
- `related`: an entity only similar to the text.

`name` rows SHALL always come first. What follows them depends on the text:

- **A lookup** — a text made only of exact terms, a one-word text that has matches, or a text
  with `order`: the `text` rows, ordered by reciprocal-rank fusion of their keyword rank and their
  dense rank computed over that tier only. Never `related` rows.
- **A question** — every other text, a one-word text with no matches included: one ranking of `text` and `related` entities together (the
  head), then the `text` rows the head left out, in their tier order. The head is the reranker's
  order ("The related tier is reranked") of the top 30 entities of a reciprocal-rank
  fusion of: per phrasing, a keyword (any word) leg and a dense leg (the first phrasing weighing
  twice each other); a keyword leg of the chunks that hold every word of the first phrasing
  (weight 2); the `text` tier's own order (its best chunk per entity, weight 1); and the graph leg
  ("A question that names an entity reaches its neighbourhood"). An entity's place in the fusion
  is its best chunk's. Whether an entity holds every word does not move it in the head; it only
  labels the row `text`.

An entity holding every word somewhere in a long document is a weak signal of what a question
asks about; ranking such entities first buried the answer under long documents that hold every
common word (a2kay-t053).

`total` SHALL count the `name` and `text` entities exactly, however many `limit` keeps, and
SHALL NOT count `related`; `related` SHALL count the `related` rows the query returns over all its pages — the
head's — on every page; they come from a capped pool and are no population. Every page's `total`, `related`, `facets`, rows and cursor
SHALL be derived from one ranking: the rows walked reach at most `total + related`, and the
cursor SHALL be present exactly when rows remain. Whether a query is a lookup or a question SHALL
be decided on the first page, never
from `limit` or the cursor's position, and carried in the cursor. A question's head SHALL be
ranked once, on the first page, and carried in the cursor: a later page SHALL NOT rerank, and
SHALL NOT show a head row twice. The rows a query pages through SHALL NOT depend on `limit`.
`limit` SHALL default to 10. No per-leg candidate cap SHALL bound the `name` or the `text` tier, and every
filter SHALL apply before any cap. A text made
only of exact terms SHALL NOT load the embedding model. The dense rank SHALL use only chunks
that already carry an embedding; while no chunk carries one, the system SHALL NOT load the
model for the query, the `text` tier SHALL keep its keyword order, and a question's head SHALL be
fused from its keyword legs alone. When `text` is a list, its first phrasing alone SHALL decide the
`name` and `text` tiers and `total`; every phrasing feeds a question's head; blank and repeated phrasings
SHALL be dropped and the cursor SHALL be bound to the whole list.

The spoke and CLI `search` SHALL return the same entities, one hit per entity named by `ref`,
with `score`, and a `total` counting only the name and text hits it can name (never a markdown
file no kind places); with `mode="lex"` it SHALL rank by the keyword leg alone with any word matching,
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
- **THEN** the first is a `text` row, the second a later `related` row, `total` is 1 and `related` is 1

#### Scenario: Related answers only when nothing else does

- **GIVEN** five notes close to a two-word text that none of them holds whole
- **WHEN** that text is searched with `limit` 3
- **THEN** three rows come back, labelled `related`, `total` is zero and `related` is 3
- **AND** the cursor leads to the other two, and no further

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

#### Scenario: A page full of exact rows ranks no related tier

- **GIVEN** three entities that hold "connection pool" and two that hold only "pool"
- **WHEN** `find(text="connection pool", limit=3)` is called and then walked to its end
- **THEN** each of the five comes back once, `total` is 3 on every page, and the reranker is called once
- **AND** walked at `limit` 2, the same five come back in the same order

#### Scenario: A question is not buried by a long document

- **GIVEN** a long note that holds every word of "which format costs the model fewest tokens" in separate sections, and a short note on comparing serialization formats by tokenizer cost that holds only some of them
- **WHEN** `find(text="which format costs the model fewest tokens")` is called
- **THEN** the short note ranks above the long note, labelled `related`, and the long note is labelled `text`

#### Scenario: A one-word text and an identifier keep their tiers

- **GIVEN** a long note that says "Fabrikam" once and a short note close in meaning that never says it
- **WHEN** `find(text="Fabrikam")` and `find(text="R-204")` are called
- **THEN** the long note is the first row of the first, no `related` row follows, and the reranker is not called for either

#### Scenario: A filter runs before the name tier is cut

- **GIVEN** twenty-three captures titled "Zephyrine a01" to "Zephyrine a23" and a person titled "Zephyrine Zz"
- **WHEN** `find(text="Zephyr", type="person")` is called
- **THEN** the person is the one `name` row and `total` is 1

#### Scenario: Search counts only what it can return

- **GIVEN** a capture and a markdown file no kind places, both saying "quokka census"
- **WHEN** the CLI calls `search(query="quokka census")`
- **THEN** one hit comes back and `total` is 1
### Requirement: The related tier is reranked

A question's head SHALL be ordered by a local cross-encoder reranker (`BAAI/bge-reranker-v2-m3`)
that reads the first phrasing with up to two best chunks of each of the top 30 fused entities, each
chunk under its context header (kind · title · parent title · heading path); an entity's score is
its best chunk's, and a `related` row's passages are shown in the reranker's order. The head is
those 30; a lookup's `related` tail is reranked the same way, and its entities past the top 30
follow in fused order. The reranker SHALL load offline — ahead of time under `serve` (the
search-warm service), else lazily and only for a question or a text that has a `related` tier — on the GPU when
there is one (MPS), else the CPU; a missing model SHALL fail loud as `SearchAssetMissingError`
naming the `rerank_model` asset. A text made only of exact terms SHALL NOT load it. While the
search-warm service holds its claim on the load, a `find` SHALL NOT wait for it: the head and the
`related` tier keep their fused order. The model call SHALL run off the event loop, one call at a time, so other
verbs are served while it runs; the candidates are read before it.

#### Scenario: The reranker decides the related order

- **GIVEN** two notes that both say "stripes", one about a zebra
- **WHEN** `find(text="animal stripes")` is called with a reranker that prefers the zebra
- **THEN** the zebra note is the first row after the `name` rows

#### Scenario: Another verb completes while the reranker runs

- **GIVEN** a `find(text=…)` whose reranker call is in progress
- **WHEN** a cheap read verb is called concurrently
- **THEN** it completes before the `find` does

#### Scenario: An identifier never loads the reranker

- **WHEN** `find(text="R-204")` is called
- **THEN** every row is a `name` or `text` row and the reranker is not loaded

#### Scenario: A find during the warm-up keeps the fused order

- **GIVEN** serve's warm service is still loading the reranker
- **WHEN** `find(text="connection pool")` is called
- **THEN** the `related` rows come in fused order and the reranker is not called

