## Why

The result-aggregation audit (`docs/research/result-aggregation-audit.md`) found three counts
that an agent receives beside rows they do not describe. Two of them count entities the agent
may not see, which entity-sensitivity forbids ("restricted is never counted"):

- **R7** `read`'s `link_counts` counted every child, withheld ones included: an MCP caller saw
  `in:decision:contained_in: 3` while `find(parent=…, transitive=False)` and the row's
  `children` both said 2. The child count leaked a restricted child.
- **R8** `intro.stats.broken_refs` counted broken links written by restricted entities, while
  `graph.broken_refs` (the listing) left them out.
- **R6** `intro.stats.nodes_total` counted inline items and `stats.sensitive` did not, so the
  shown count plus the withheld count did not add up to the CLI's count.

## What Changes

- `read.link_counts` counts only the children the caller can see; it agrees with
  `find(parent=…, transitive=False).total` and the row's `children`.
- `intro.stats.broken_refs` counts the broken links of the listing the same caller gets
  (one store read, `broken_refs_seen(visibility)`, serves both).
- `intro.stats.nodes_total` counts entities, as `sensitive` does: an inline item counts with
  its owner. `nodes_total + Σ sensitive` is the vault's entity count.

## Capabilities

### Modified Capabilities

- `entity-sensitivity`: a count never includes what the caller cannot see.
- `discovery-handshake`: `stats.nodes_total` counts entities.

## Impact

- `services/entity_view.py` (`link_rows`), `services/discovery.py` (`stats_section`),
  `services/graph_store.py` (`broken_refs_seen`), `services/retrieval.py` (`broken_refs`).
- Tests: new `tests/services/test_result_invariants.py`; two stats tests compared against the
  unfiltered listing and now compare against the caller's.
