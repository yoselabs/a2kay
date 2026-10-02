## Why

A full reindex only upserted: a node whose file was deleted, or moved to another address, stayed in the graph. Links to it kept resolving, so `graph doctor` on a long-lived instance reported 0 broken links where a fresh index of the same vault found 13 (2026-10-02, the decisions the v2 conversion turned into options). The conversion's own "no new broken link" check passed on that false zero. Bead a2kay-0xf.

## What Changes

- An index walk over the whole vault drops every file-backed node it did not meet, with its edges and derived nodes, before links are bound — so a link to a deleted entity waits again and shows as broken.
- The same walk drops derived (inline-item) nodes whose owner is gone or whose owner's kind no longer declares inline items: v2 removed `statements` from kinds whose files remain, and the owner sweep runs only for kinds that still have the field (6 such links on the replay).
- A scoped walk (named paths) is unchanged; its deletes still come as `removed`.

## Capabilities

### Modified Capabilities
- `graph-index`: a whole-vault index leaves the graph the vault describes.

## Impact

`src/a2kay/services/graph_indexer.py` (`index_vault`). Reached by `admin reindex`, startup indexing and drift recovery.
