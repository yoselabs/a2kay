## MODIFIED Requirements

### Requirement: Agent-facing hybrid search verb

The system SHALL expose a `search` verb (slug `search`) on the agent surfaces (MCP/API/CLI) with the signature `search(query, limit=8, kinds?, mode="hybrid")`. It SHALL perform hybrid retrieval — keyword (BM25) and dense semantic (vector cosine) — fused into a single ranking, and return a page of hits. Each hit MUST include `node_uri`, `type`, `file`, `line`, `snippet`, and `score`, so a caller can find-then-read and join the hit to the graph. When `kinds` is given, both legs SHALL rank only chunks of those entity kinds. When `mode` is `lex`, the system SHALL run the keyword leg only and SHALL NOT load the embedding model.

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
