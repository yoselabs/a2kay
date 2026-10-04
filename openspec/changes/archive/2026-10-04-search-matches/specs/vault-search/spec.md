## MODIFIED Requirements

### Requirement: Agent-facing hybrid search verb

The system SHALL expose a `search` verb (slug `search`) on the agent surfaces (MCP/API/CLI) with the signature `search(query, limit=8, kinds?, mode="hybrid")`. It SHALL return a page of hits, at most one per entity (a file with no entity is its own group), and a `total`. Each hit MUST include `node_uri`, `type`, `file`, `line`, `snippet`, `score`, and, in `hybrid` mode, `match` and `hits`, so a caller can find-then-read and join the hit to the graph.

A `hybrid` query SHALL be parsed into words and exact terms. An exact term is an identifier (a token holding a digit or an inner `/`, `-`, `_`, `.` or `:`) or a double-quoted phrase, and SHALL match only whole, at word boundaries, as `grep -w` would. Hits SHALL come in three tiers, in this order, each labelled by `match`:

- `name`: the query is the entity's ref, id, title or one of its aliases;
- `text`: every word and every exact term of the query occurs somewhere in the entity, across its chunks; `hits` counts the matching chunks; the tier SHALL be ordered by reciprocal-rank fusion of its keyword rank and its dense rank computed over that tier only;
- `related`: keyword (any word) and dense similarity, offered only when the query has no `name` and no `text` hit, and never for a query made only of exact terms.

`total` SHALL count the `name` and `text` entities exactly, however many `limit` keeps, and SHALL NOT count `related`. No per-leg candidate cap SHALL bound the `text` tier. A query made only of exact terms SHALL NOT load the embedding model. The dense rank SHALL use only chunks that already carry an embedding; while no chunk carries one, the system SHALL NOT load the model for the query, the `text` tier SHALL keep its keyword order, and `related` SHALL be the keyword leg alone.

When `kinds` is given, every tier SHALL return only entities of those kinds. When `mode` is `lex`, the system SHALL rank by the keyword leg alone with any word matching, one hit per entity, without `match` or `total`, and SHALL NOT load the embedding model, including when the search index is cold and must be built first.

#### Scenario: Hybrid search returns the canonical document first

- **GIVEN** a vault indexed for search containing a document about optimistic concurrency
- **WHEN** `search(query="optimistic concurrency if_version")` is called
- **THEN** the top hit's `file` is that document and the hit carries its `node_uri`, `line`, and a `score`

#### Scenario: Exact-term query is served by the keyword leg

- **GIVEN** an indexed vault
- **WHEN** `search` is called with a rare exact token that appears verbatim in one chunk
- **THEN** that chunk appears in the results (BM25 leg contributes it even if the dense leg ranks it low)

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

## ADDED Requirements

### Requirement: The keyword index keeps digits and rebuilds itself on a tokenizer change

The keyword (BM25) index SHALL keep digits in its tokens, so `R189`, `C22` and `2026` are terms, while keeping English stemming and stopwords for prose. The index SHALL record the tokenizer configuration it was built with; a keyword read on an index built under another configuration SHALL rebuild the keyword index first. That rebuild SHALL NOT re-chunk or re-embed.

#### Scenario: An index from before the change is rebuilt on first read

- **GIVEN** a search index whose keyword index was built with the old, digit-stripping configuration
- **WHEN** `search(query="R189")` runs
- **THEN** the keyword index is rebuilt and research `326`, which mentions `R189`, is returned
- **AND** no chunk loses its embedding
