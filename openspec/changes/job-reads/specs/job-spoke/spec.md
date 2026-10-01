## ADDED Requirements

### Requirement: A job reads edges and search results in sets

The spoke SHALL offer `graph.edges(edge_type, source_type?, limit, cursor)`, returning one page of
edges of that type with source, target and text. Entity summaries SHALL carry `derived_from` for an
inline item and SHALL NOT require a `path`. `ctx.search(text, kinds?, mode?, limit)` SHALL search
only the named kinds when `kinds` is given, and SHALL skip embeddings when `mode` is `lex`. A job
SHALL NOT receive a SQL interface or a store handle.

#### Scenario: All evidence edges in one page

- **GIVEN** 300 statements, 40 of them with an `evidence` edge
- **WHEN** a job calls `ctx.graph.edges(edge_type="evidence", limit=500)`
- **THEN** it receives the 40 edges in one call

#### Scenario: Search restricted to statements

- **GIVEN** a statement mentioning "Acme" and a project titled "Acme"
- **WHEN** a job calls `ctx.search("Acme", kinds=["statement"], mode="lex")`
- **THEN** only the statement is returned
