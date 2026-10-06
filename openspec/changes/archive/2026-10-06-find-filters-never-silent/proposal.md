## Why

The 2026-10-06 cold-agent review hit two silent empty answers on the real vault:

- `find(type=call, where={"people": "person/105"})` returned 0 while `facet=people` counted 28
  calls for the same person. A link field's values are stored in the file's spelling
  (`[[person/105|Name]]`), and `where` compared that text with the ref.
- `find(text=…)` with a narrowing filter (`type`, `backlinks_of`, `where`) returned no related
  rows: the related tier ranked the whole vault, kept its top candidates, then dropped the ones
  the filters rule out. A narrow filter kept nothing.

## What Changes

- **A link field in `where` names an entity**, a ref or a name, resolved like `backlinks_of`:
  one naming no entity is refused (`not_found`). It matches the edge the field makes, so
  `where={"people": "Robin Vale"}` finds the calls that link Robin. Only `=` and `!=` apply.
- **The related tier ranks inside the filters**: each leg (lexical, vector, graph) is cut to the
  entities the filters admit before it takes its top candidates.

## Capabilities

### Modified Capabilities

- `graph-index`: link-field filters and the related tier under filters.

## Impact

- `query_filter.py` (link values), `graph_store.py` (`Predicate` kind `link`), `retrieval.py`
  (resolution; `within` to the related tier), `search/fuzzy.py`, `search/index.py` (`within`).
