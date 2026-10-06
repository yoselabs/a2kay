## 1. Tests first

- [x] 1.1 `assert_page_invariants` and `walk_pages` in `tests/_helpers.py`
- [x] 1.2 `test_result_invariants.py`: find matrix (text name/text/related/mixed/none × filter none/type/parent × order × facet none/column/wide/list × CLI/MCP × limit 1/3/20)
- [x] 1.3 R1/R1b related counted beside total; R2 exact rows independent of limit; R3 truncated facet; R10 filter before the name-tier cut; `withheld` relation
- [x] 1.4 R9 a name and a text match written between pages repeat nothing
- [x] 1.5 R4 `graph.edges` walk; R5 `search.total`
- [x] 1.6 `test_find_fuzzy_tier.py` walks at limits 1, 2, 3, 20; `related` asserted beside `total`
- [x] 1.7 `test_questions.py` asserts the page invariants on every `find` question

## 2. Implementation

- [x] 2.1 `_Match` / `_Ranked` / `_Window`; `_exact` and `_related` return values; `_window` cuts the page
- [x] 2.2 Fill decided from the exact tiers on page 1, carried in the cursor; related rows fill the last page's room
- [x] 2.3 Keyset on `(tier, score, label, uri)`, anchor re-ranked on resume
- [x] 2.4 `FindPage.related`, `Facets.truncated`
- [x] 2.5 `nodes_prefixed(limit=None)`, `edges_of_type(visibility)`, `search(entities=…)`
- [x] 2.6 `find` tool text; MCP tool-list snapshot regenerated (inside the 12 KB budget)
- [x] 2.7 `make check` green
