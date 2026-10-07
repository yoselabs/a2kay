## 1. Reads

- [x] 1.1 Tests first: `tests/core/test_sections.py` (fill with sections, reachability, heading-less fill); `tests/routers/test_read_size.py` (link shares, incoming mention, extra omitted). Verify: they fail before 1.2
- [x] 1.2 `core/sections.py` `_filled`; `services/entity_view.py` group shares and `OMITTED_FIELDS`; `wire/models.py` `omitted_fields`. Verify: 1.1 passes; tests pinning the 1,500-byte lead updated to the filled body
## 2. Find

- [x] 2.1 Tests first in `tests/routers/test_wire_v2_scenarios.py`: facet title, `related_more`, child after a linked result. Verify: they fail before 2.2
- [x] 2.2 `services/retrieval.py` `_neighbours` and `_facets`; `wire/models.py`. Verify: 2.1 passes
## 3. Close

- [ ] 3.1 `make check` green; restart the owner's daemon; re-read project/155 and claim/455 and a call that broke the budget
