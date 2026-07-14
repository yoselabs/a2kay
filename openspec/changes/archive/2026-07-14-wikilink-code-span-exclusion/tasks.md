# Tasks — wikilink code-span exclusion

Tests-first (AGENTS.md §2). `make check` green + a full `admin.reindex` driving live-vault
`broken_refs` to 0 is the gate.

## 1. Shared code-span-aware extraction

- [x] 1.1 Write failing tests (`tests/core/test_links.py`): inline-code `[[me]]` skipped; fenced-code
      `[[example]]` skipped; `~~~` fence respected; a real link next to a code example still yielded;
      plain-prose links unchanged.
- [x] 1.2 Add `core.links.iter_body_wikilinks(body)` + `_code_ranges(body)` masking fenced blocks and
      inline code; export it.
- [x] 1.3 Route `graph_indexer._index_edges_for` body loop through `iter_body_wikilinks` (drop the
      direct `WIKILINK_RE.finditer`); update the import.
- [x] 1.4 Route `validation._iter_wikilinks` through `iter_body_wikilinks`; update the import.

## 2. Gate

- [x] 2.1 `make check` green (929 passed, no carve-outs).
- [x] 2.2 Full `admin.reindex` on the real vault → `graph_validate_vault` broken_refs = **0**
      (down from 84: full re-derive cleared 67 stale bare-evidence edges, this change cleared the
      remaining 17 illustrative code-span examples).
