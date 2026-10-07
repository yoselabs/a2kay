## 1. Reads

- [x] 1.1 Tests first: `tests/core/test_sections.py` (fill with sections, reachability, heading-less fill); `tests/routers/test_read_size.py` (link shares, incoming mention, extra omitted). Verify: they fail before 1.2
- [x] 1.2 `core/sections.py` `_filled`; `services/entity_view.py` group shares and `OMITTED_FIELDS`; `wire/models.py` `omitted_fields`. Verify: 1.1 passes; tests pinning the 1,500-byte lead updated to the filled body
## 2. Find

- [x] 2.1 Tests first in `tests/routers/test_wire_v2_scenarios.py`: facet title, `related_more`, child after a linked result. Verify: they fail before 2.2
- [x] 2.2 `services/retrieval.py` `_neighbours` and `_facets`; `wire/models.py`. Verify: 2.1 passes
- [x] 2.3 A body under one big heading grows into it by whole lines (`_into_section`); test in `tests/core/test_sections.py`
## 3. Close

- [x] 3.1 `make check` green; restart the owner's daemon; re-read project/155 (body 348 B -> 7.0 KB, the incoming mention shown), claim/455 (every link group shown), call/2026-06-05_08-49-45Z (46 KB -> 8.6 KB read). 600 sampled reads: median cut read 11.9 KB (review: 4.3 KB), 0 over 12 KB (review: 44)
