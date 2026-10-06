## Context

Audit: `docs/research/result-aggregation-audit.md`. Owner decisions (2026-10-07): page the exact
tiers by keyset on `(tier, score, uri)`; return the related tail as one final unpaged page; decide
on page 1 whether it is shown and carry that in the cursor; `total` stays the exact count and the
related rows get their own count.

## Decisions

### D1. One frozen ranking; every field reads it

`_exact` returns `_Ranked`: a sorted tuple of `_Match(uri, tier, score, label, cids, hits)` plus
the withheld count. `_related` returns a tuple of related matches; neither mutates an argument.
`_window(ranked, after, limit, fills)` is the only place rows, cursor and room are computed;
`_Window.with_related(tail)` returns a new window. `total = len(ranked.matches)`, facets count
`ranked.uris()`, `related = window.related`.

### D2. The related tail fills the room on the last exact page

Read "one final unpaged page" as: the related rows fill the room the exact rows leave on the page
where they run out, and no cursor follows. The alternative — a page of their own after the exact
rows — needs either a rerank on the page before it (to know whether to mint a cursor) or an empty
final page, the R4 shape. Consequences:

- `n <= limit` always; the rerank runs once, on that page only, as before.
- A page whose exact rows fill it exactly carries no related rows (`3` exact at `limit 3`).
- The exact rows walked do not depend on `limit`; the related rows shown do (the room).

### D3. The fill decision comes from the exact tiers, not the page

`fills = not exact_only and (no exact match or (SETTINGS.fill and not lookup))`. It used to also
require room on the page at the cursor's offset, which made the set depend on the offset (R2).
Decided on page 1, carried in the cursor (`[tier, score, label, fills]`), obeyed after.

### D4. Keyset with the anchor re-ranked

BM25 and RRF are relative: a write that adds a matching entity moves every score, so a stored
score alone can put the anchor elsewhere and repeat a row. On resume the anchor uri is looked up
in the current ranking and the page continues after its current position; only when the anchor
left its tier (deleted, retitled) does it resume after the stored key. A row written before the
anchor is not shown on a later page — the keyset's usual trade (a skip, never a repeat).

Name rows sort by a synthetic score (ref 3, exact name 2, prefix 1) then folded title, so the
published order (ref first, exact before prefix, alphabetical) holds.

### D5. Filters before caps; counts after filters

- `nodes_prefixed(limit=None)` for the name tier: the tier is counted, so it is never cut; the
  three-character floor bounds it. The graph leg keeps its cap of 20 (it ranks, never counts).
- `edges_of_type(visibility)` filters both ends in SQL before `LIMIT` (R4 fixed, not documented).
- `search(entities=…)` cuts the text tier to the keys `hits()` can name before counting (R5).
- `Facets.truncated`: the store is asked for 21 values; 20 are shown.

### D6. Invariants are relations, asserted everywhere

`assert_page_invariants(page, offset, limit)`: `n <= limit`; `offset + n <= total + related`;
cursor iff rows remain; one row per entity; `related` == related rows shown, after the exact
ones; facet counts `<= total`, summing to `total` for a single-valued field unless truncated.
`walk_pages` follows the cursor and adds "no entity on two pages". `withheld` is checked as a
relation in `test_result_invariants.py`: `total + withheld` equals the total of a private opt-in.

## Risks

- A cursor minted before this change is refused as malformed (its payload is an offset). Agents
  re-ask the first page; cursors are short-lived.
- An uncapped prefix tier for a common three-letter start ("the") can be long; it is paged.
