## Why

`find(text=<question>, limit=3)` returned three `related` rows, `total: 0` and a `next_cursor`
(bead `a2kay-ge5f`); an agent read it as "nothing found". The result-aggregation audit
(`docs/research/result-aggregation-audit.md`) showed it is a class: one response's fields were
derived from different sources. `_text_page` counted `total` and `facets` before `_fill_related`
mutated the evidence in place and cut rows and the cursor after; the fill decision depended on the
cursor's offset; the cursor was an offset into a list rebuilt on every call; and several counts
came from a second query or ran a filter after a cap:

- R1, R1b: related rows beyond `total`, a cursor with nothing counted after it.
- R2: the rows a query paged through depended on `limit`.
- R3: a facet cut at 20 values without saying so.
- R4: `graph.edges` filtered withheld edges after the page was cut: empty pages with a cursor.
- R5: `search.total` counted a markdown file no kind places, then dropped its hit.
- R9: a write between two text pages repeated a row (an offset cursor).
- R10: the name tier's prefix half was capped at 20 before the `type` filter ran.

## What Changes

- **One ranking, one window.** The text path builds one frozen ranking of the exact tiers (each
  match carries its tier, score and evidence) by functions that return values; one window function
  derives the page's rows, cursor and room from it; `total`, `facets` and `withheld` read the same
  ranking.
- **`related` is counted beside `total`.** `FindPage.related` counts the page's related rows;
  `total` stays the exact tiers' count. The related rows fill the room the exact rows leave on
  their last page, never a page of their own; no cursor follows them. Whether they follow is
  decided from the exact tiers on the first page and carried in the cursor.
- **Text pages page by keyset** on `(tier, score, ref)`, resuming after the cursor's row where it
  ranks now.
- **`facets.truncated`** when values were cut.
- **Filters before caps**: the name tier's prefix half is uncapped (filters run on all of it);
  `graph.edges` filters withheld ends in SQL before `LIMIT`; `search` counts only hits it can name.
- The `find` tool text says what `total` and `related` count.
- Invariant tests: `assert_page_invariants` and `walk_pages` (tests/_helpers.py), run on every
  contract question, the fuzzy-tier fixtures at limits 1, 2, 3, 20, and a matrix of find variants
  × filters × order × facets × principals.

## Capabilities

### Modified Capabilities

- `vault-search`: `related` count, the related tail's place, filters before caps, `search.total`.
- `graph-index`: keyset paging of text rows; `facets.truncated`.
- `job-spoke`: `graph.edges` never pages an empty page with a cursor.

## Impact

- `services/retrieval.py` (text path, facets, edges, search), `services/graph_store.py`
  (`edges_of_type(visibility)`, `nodes_prefixed(limit=None)`), `services/search/query.py`
  (`entities`), `wire/models.py` (`FindPage.related`, `Facets.truncated`), `routers/graph.py`
  (tool text; the MCP tool-list snapshot).
- Wire: two optional fields, absent when empty. A text cursor minted before this change is still
  a `k2.` cursor but its payload no longer parses: it is refused as malformed; start again.
