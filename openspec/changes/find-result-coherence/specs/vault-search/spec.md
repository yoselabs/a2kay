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
match only whole, at word boundaries, as `grep -w` would. Rows SHALL come in three tiers, in
this order, each labelled by `match`:

- `name`: the text is the entity's ref, id, title or one of its aliases; then, for a text of
  three characters or more, the entities whose title or an alias starts with it, ignoring case,
  after every exact name — served from the graph index, so it answers before the search index
  is built;
- `text`: every word and every exact term occurs somewhere in the entity, across its chunks;
  `hits` counts the matching chunks; the tier SHALL be ordered by reciprocal-rank fusion of
  its keyword rank and its dense rank computed over that tier only;
- `related`: entities only similar to the text, filling the room the `name` and `text` rows
  leave on their last page, never a page of their own and never followed by a cursor; never for a text made only of exact terms, never when `order` is given, and not after
  the matches of a one-word text (a lookup: "Fabrikam" lists what says Fabrikam). Ranked by
  reciprocal-rank fusion of, per phrasing, a keyword (any word) leg and a dense leg (the first
  phrasing weighing twice each other), plus the graph leg ("A question that names an entity
  reaches its neighbourhood"); then reordered by the reranker ("The related tier is reranked").

`total` SHALL count the `name` and `text` entities exactly, however many `limit` keeps, and
SHALL NOT count `related`; `related` SHALL count the `related` rows of the page, which come from a
capped pool and are no population. Every page's `total`, `related`, `facets`, rows and cursor
SHALL be derived from one ranking of the exact tiers: a page's rows reach at most `total +
related`, and the cursor SHALL be present exactly when rows remain. Whether a related tail follows
SHALL be decided from the exact tiers alone on the first page, never from `limit` or the cursor's
position, and carried in the cursor; the `name` and `text` rows a query pages through SHALL NOT
depend on `limit`. No per-leg candidate cap SHALL bound the `name` or the `text` tier, and every
filter SHALL apply before any cap. A text made
only of exact terms SHALL NOT load the embedding model. The dense rank SHALL use only chunks
that already carry an embedding; while no chunk carries one, the system SHALL NOT load the
model for the query, the `text` tier SHALL keep its keyword order, and `related` SHALL be the
keyword leg alone. When `text` is a list, its first phrasing alone SHALL decide the `name` and
`text` tiers and `total`; every phrasing feeds the `related` tier; blank and repeated phrasings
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

- **WHEN** a word text matches no name and no text, with `limit` 3
- **THEN** three rows come back, labelled `related`, `total` is zero, `related` is 3 and there is no cursor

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
- **WHEN** `find(text="connection pool", limit=3)` is called
- **THEN** the three are returned with `total` 3, no `related` and no cursor
- **AND** walked at `limit` 2, the same three come back and the last page carries one `related` row

#### Scenario: A filter runs before the name tier is cut

- **GIVEN** twenty-three captures titled "Zephyrine a01" to "Zephyrine a23" and a person titled "Zephyrine Zz"
- **WHEN** `find(text="Zephyr", type="person")` is called
- **THEN** the person is the one `name` row and `total` is 1

#### Scenario: Search counts only what it can return

- **GIVEN** a capture and a markdown file no kind places, both saying "quokka census"
- **WHEN** the CLI calls `search(query="quokka census")`
- **THEN** one hit comes back and `total` is 1
