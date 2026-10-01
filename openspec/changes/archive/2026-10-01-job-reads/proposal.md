## Why

A job reaches a2kay only through the spoke: entity CRUD and four graph reads. The evidence
matcher cannot become a job on that (a2kay-dhl): it needs every `evidence`/`rejected_evidence`
edge at once (one SQL query today; over the spoke it would be one read per statement, ~1,300),
statement nodes with their owner, and a lexical search restricted to statement text (the matcher
only became affordable by querying statement chunks alone). Any future ranking or triage job needs
the same set-oriented reads. (Fable review, 2026-10-01.)

## What Changes

- `graph.edges(edge_type, source_type?, limit, cursor)` on the spoke: one page of edges of a type.
- `EntitySummary` gains `derived_from` (the owner of an inline item); `path` becomes optional, since
  an inline item has no file.
- `search` takes a kind filter and a `lex` mode, reachable from `ctx.search`; the reserved `scope`
  parameter becomes the kind filter.
- No SQL and no store handle reach a job.

## Capabilities

### Modified Capabilities

- `job-spoke`: set-oriented reads.

## Impact

No behaviour change for agents; three additions to the spoke and `ctx`.
