## REMOVED Requirements

### Requirement: The old DuckDB search file is removed on start

**Reason**: Folded into store-lifecycle's "The owner deletes files no store can read", which also deletes `*.corrupt-*` copies of DuckDB files (lean-logs D6).
**Migration**: None; the owner's start still deletes `search.duckdb` and its siblings, and the first `search` builds `search.sqlite`.
