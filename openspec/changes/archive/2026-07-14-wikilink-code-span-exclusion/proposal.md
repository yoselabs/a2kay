## Why

A `[[wikilink]]` written inside a code span — `` `[[me]]` `` inline or a fenced block — is a
**syntax example**, not a link. The real KB carries research and decisions *about* wiki-link
conventions (PKM identity-file research, the id-link-format decisions) with literal `[[me]]`,
`[[wikilinks]]`, `[[Wiki-Link]]` in code. The extractor parsed them as real links, so each became a
pending edge and a **broken-ref false positive** — a whole class of them (17 on the live vault),
violating the hard invariant that the KB contains **zero** broken refs. Every markdown renderer
(Obsidian, CommonMark) already ignores `[[...]]` inside code; the graph must too.

## What Changes

- **Body wikilink extraction skips code spans.** A new shared `core.links.iter_body_wikilinks(body)`
  masks fenced code blocks (```` ``` ````/`~~~`) and inline code (`` `…` ``) and yields only the
  `[[wikilinks]]` outside them.
- Both extraction sites route through it: the graph indexer's edge extraction
  (`graph_indexer._index_edges_for`) and the validation service's ref check
  (`validation._iter_wikilinks`) — one body-scan, so a code-span example can never become an edge, a
  pending ref, or a broken-ref finding on either path.

## Capabilities

### New Capabilities
<!-- none -->

### Modified Capabilities
- `id-links`: the wikilink grammar excludes `[[...]]` occurrences inside code spans from body link
  extraction (they are examples, not links).

## Impact

- **Code**: `src/a2kay/core/links.py` (new `iter_body_wikilinks` + `_code_ranges`),
  `src/a2kay/services/graph_indexer.py` and `src/a2kay/services/validation.py` (route through it,
  drop the direct `WIKILINK_RE.finditer`).
- **Data**: no vault changes; the graph/refs re-derive on `admin.reindex`. On the live vault this
  clears the illustrative-example broken-ref class, taking `broken_refs` to **0**.
- **Tests**: `tests/core/test_links.py` (inline/fenced/mixed cases).
