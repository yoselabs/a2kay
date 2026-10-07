## Why

The 2026-10-07 read-limits review (`~/Documents/Drop/a2kay-review-dates-reads/review.md`, Part B)
measured all 7,384 default reads of the owner's vault:

- 31% of reads are cut, and a cut read used a median 4.3 KB of its 12 KB: the body stopped at
  the lead (median 508 bytes). project/155 returned 348 bytes of body.
- 44 reads broke the 12 KB budget, all calls: fields are never cut, and `extra` (migration
  leftovers) reached 48 KB. `extra` was 17% of all read bytes.
- The 20-link cap ordered rows A→Z by edge: 187 entities hid an incoming link, 23 a whole
  group. claim/455 showed its counter-evidence and none of its evidence.
- `find`'s `related` (3 per row) said nothing when cut, ranked a container's own children
  before the result it is confused with, and facet values on link fields were bare refs.

## What Changes

- A cut body is its lead extended by whole sections (or whole lines) up to the budget; the
  outline lists only what the body does not show.
- A plain read leaves out `extra` and names it in `omitted_fields`; `section="*"` has it.
- Past the 20-link cap, every `(edge, dir)` group keeps two rows; a mention's `in` comes before
  its `out`.
- A text row carries `related_more`; among results, a child ranks last in `related`.
- A link facet value carries `title`.

## Capabilities

### Modified Capabilities

- `entity-crud`: long-body reads, the link list, the read's fields.
- `graph-index`: facet values.
- `vault-search`: related rows.

## Impact

- Code: `core/sections.py` (`_filled`, `_whole_lines`), `services/entity_view.py`
  (`OMITTED_FIELDS`, `GROUP_SHARE`, `_row_order`, `_shared`), `services/retrieval.py`
  (`_neighbours`, `_facets`), `wire/models.py` (`EntityRead.omitted_fields`,
  `EntityRow.related_more`, `FacetValue.title`).
- Wire: three optional keys added; a cut read is larger (up to the same 12 KB budget).
