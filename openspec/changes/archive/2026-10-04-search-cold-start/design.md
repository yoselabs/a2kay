## Context

Diagnosis and measurements: `docs/design/web-ui/search-cold-start.md`. The archived
`a2kay-search` design D6 chose "build lazily on first `search` if empty". That made the first
reader pay for the whole embedding stack, whatever the mode.

## Decisions

### D1. Lexical build, embeddings after

`SearchStore.build` writes every chunk with `emb = NULL` and the BM25 index, and imports nothing
from the embedding stack. `embed_pending` selects rows with `emb IS NULL`, embeds them, and updates
them. The update matches on `cid` **and** `body`: `cid` is `max + 1`, so a delete and insert between
the select and the update can reuse a cid, and a vector must never land on a row whose text it was
not computed from. Matching the body makes that race harmless (same text, same vector).

### D2. A built marker, not a row count

`search_meta` row `built = <MODEL_NAME>:<EMBED_DIM>:<schema version>`, written in the build's
transaction. Cold means absent or different. This replaces `is_empty`, ends the empty-vault rebuild
loop, and makes the model/dimension boundary in `embed.py` a checked one. `update_file` and
`remove_file` stay no-ops while cold: the build reads every file from disk anyway.

### D3. `ensure` vs `rebuild`

`Index.ensure()` brings a model up only if it has never been built. `GraphIndex.ensure` is a no-op
(boot keeps the graph current); `SearchIndex.ensure` runs the lexical build when cold. `rebuild`
is unchanged in meaning: `admin.reindex` re-derives everything, embeddings included, because a CLI
reindex has no warm service behind it.

### D4. The connection is touched off the loop only through a cursor

Reads do not take the write guard (`core/write_guard.py`). A cold build runs in a thread, so it
must not share the main connection with a read on the loop. The build opens `conn.cursor()` (its
own DuckDB connection to the same database) and runs DROP, CREATE, INSERT, FTS and the marker in
one transaction. `is_built`, asked from both the loop and the build thread, reads on a cursor of its
own too; the only main-connection call left in a thread is `.cursor()`, which reads no result state. Readers on the main connection see the old index or the new one, never a dropped
table. Embedding vectors are computed in a thread with no database access; selects and updates run
on the loop.

### D5. The search verb

`search` checks the marker on the loop. When cold it takes the write guard (not the write scope:
`search` is a read verb and the scope refuses read verbs; the build touches no vault path, so there
is nothing to commit) and runs `IndexSet.ensure` in a thread. The hybrid query vector is computed in
a thread too, outside the guard. The ranking reads run on the loop.

### D6. Warm service (revises archived a2kay-search D6)

`search-warm` runs in the serve lifespan, is never awaited before the lifespan yields, and loops:
ensure (lexical, guarded, in a thread) → wait `settle` (30 s) → embed pending rows in batches of 64
→ sleep `tick` (5 s) when nothing is pending. The settle exists because the model import holds the
GIL for much of its 12-40 s; starting it at boot would slow the calls the handshake budget protects.
Until the first chunk is embedded, a hybrid `search` runs as `lex` rather than load the model to
rank a query vector against nothing. It is the only thing that embeds outside `admin.reindex`. Lexical is now eager and cheap;
embeddings eager but backgrounded.

### D7. Teardown waits for the thread

Cancelling a task blocked in `asyncio.to_thread` does not stop the thread. The serve lifespan
closes the search store after cancelling services (Invariant D), so a thread still holding a cursor
would race the close. Off-loop work runs through a helper that, on cancellation, waits for the
thread to finish before re-raising. The cost: a shutdown during the model import waits for the
import.

## Risks

- Hybrid quality is lower until the backlog drains (minutes on a large vault, once).
- An index built before this change is rebuilt and re-embedded once.
