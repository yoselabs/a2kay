# Search cold start — why the first `search` takes 12–40 s

Status: diagnosis + proposal. No code changed.
Date: 2026-10-04.

## Summary

- The first `search` call builds the whole search index inline, inside the verb.
- The build embeds every chunk, so it loads the embedding stack (torch + transformers + bge-small).
  This happens even for `mode="lex"`.
- Loading that stack is most of the cost. Measured in a fresh process: `import torch` 9.7 s,
  `import transformers` 28.7 s (cold disk cache), weights 2.2 s.
- The same call also re-derives the whole graph (no `changed_only`), which boot already did.
- Writes made before the first search are not indexed: `update_file` is a no-op until the table
  exists. The full build picks those files up later from disk.

## Reproduction (throwaway vault, `k` pack, 20 `note` creates)

Script: wraps `GraphIndex.rebuild`, `SearchIndex.rebuild`, `LocalEmbedder._ensure_model`,
`embed_documents`, `embed_query`; runs `init_and_build` under a temp dir, creates 20 notes
through `entity_router.create`, then calls `search_router.search(query="zephyr", mode="lex")` twice.

| step | time |
|---|---|
| `search_chunks` table after 20 creates | does not exist |
| first `search(mode="lex")` | 19.5–22.0 s |
| of which `SearchIndex.rebuild` | 19.4–21.9 s |
| of which model load (`_ensure_model`) | 16.0–16.6 s |
| of which `GraphIndex.rebuild` | 0.06–0.10 s (toy vault; O(vault) on a real one) |
| `embed_query` calls | 0 (lex mode does skip the query embedding) |
| second `search(mode="lex")` | 0.01 s |

Fresh-process import split: torch 9.68 s, transformers 28.69 s, weights 2.21 s. The import is
the 12–40 s range; it varies with the OS file cache.

## Root cause

1. **Lazy build in a read verb.** `src/a2kay/services/retrieval.py:179-180` —
   `if self._search.is_empty() and self._indexes is not None: self._indexes.rebuild()`.
   This is the D6 decision in `openspec/changes/archive/2026-06-12-a2kay-search/design.md`
   ("lazily on first `search` if empty"). `build_components` skips the search build on purpose
   (`src/a2kay/app.py`, comment above the boot `index_vault` call).
2. **The build always embeds, whatever the mode.** `src/a2kay/services/search/index.py:97`
   (`_insert_rows`) → `index.py:174` (`embed.embed_documents(...)`) → `anyembed.LocalEmbedder._ensure_model`
   (imports torch + transformers, loads weights). The FTS index is created only after that
   (`index.py:98`). `mode="lex"` skips only the query embedding (`services/search/query.py:57-58`).
   The build has no lexical-only path.
3. **The cold path rebuilds the graph too.** `IndexSet.rebuild` (`services/indexes.py:194-196`)
   fans out to `GraphIndex.rebuild` (`indexes.py:131-133`), which is a full `index_vault` with no
   `changed_only`. Boot already brought the graph up to date incrementally. The `app.py` boot comment
   records that a full graph re-derivation once pushed cold start past the 30 s MCP handshake
   (~250+ entities). On the real vault this is a second O(vault) cost on the first search.
4. **It blocks the event loop.** `routers/search.py:59` calls `self._retrieval.search(...)`
   synchronously inside `async def search`. While the build runs, every other MCP call on that
   server waits.
5. **It runs outside the write guard.** The lazy build writes both DuckDB sidecars (drop and
   recreate `search_chunks`, re-derive graph rows) from a read verb, without the `WriteScope`
   that every other write takes (`app.py`, `WriteScope(guard=WriteGuard(), ...)`).

## Why creates don't feed the index

Incremental indexing already exists. It does **not** go through `ChangeEvent`. It runs
synchronously in the write path:

```
entity.create → VaultEntityStore → IndexSet.apply(changed=[rel])   files/store.py:179 (also :253 :274 :310 :336 :388)
reconcile / fs-watcher → IndexSet.apply(...)                         services/reconciler.py:125
IndexSet.apply → SearchIndex.apply → SearchStore.update_file          services/indexes.py:158-163
```

The gap is `services/search/index.py:187-188`:

```python
if not self._table_exists():
    return
```

Before the first search the table does not exist, so every create, update and move is
dropped. The data is not lost (it is on disk, and the lazy full build reads it), but the
index stays empty and the first reader pays for the full build.

Two more defects in the same area:

- **Empty vault or all-unsearched vault.** `is_empty()` (`index.py:71-76`) counts rows. If the
  table exists with 0 rows, every `search` call triggers a full rebuild again.
- **First write after a restart pays the import.** Once the index exists on disk,
  `update_file` → `_insert_rows` → `embed_documents` (`index.py:190`, `:174`) runs inside the
  write guard. In a fresh process the first create imports torch + transformers synchronously
  (12–40 s) and blocks every other write behind it. This comes from reading the code plus the
  import split above; the in-process repro could not show it because torch was already imported.

## Proposed fix

### 1. Lexical path that does not need embeddings

- Make `emb` nullable. Split `build` into:
  - `build_lexical(vault, schemas)`: walk, chunk, insert rows with `emb = NULL`, create the FTS index.
    No ML import.
  - `embed_pending(batch)`: `SELECT cid, body WHERE emb IS NULL`, embed, `UPDATE`. Resumable,
    idempotent, can run in the background.
- `vec()` filters `emb IS NOT NULL`. Hybrid on a partly embedded index degrades to mostly
  lexical instead of blocking. Optional: return a `partial: true` hint on the page.
- `update_file` inserts rows with `emb = NULL` and marks FTS dirty (keep the deferred-FTS
  design at `index.py:115-139` as is). Embedding moves off the write path, so a create never
  imports torch.

### 2. A real "built" marker instead of row count

If `update_file` starts creating the table on demand, `is_empty()` returns false after the
first create, and the full build for files that already existed **never runs**. So:

- Store `built = <MODEL_NAME>:<EMBED_DIM>:<schema-version>` in `search_meta` (the table already
  exists, `index.py:122-133`), written at the end of `build_lexical`.
- "Cold" means the key is absent or differs. This also fixes the empty-vault loop and enforces
  the model/dim boundary that `embed.py:10-11` describes. Nothing checks that boundary on open today.
- `update_file` keeps no-oping while not built (the full build reads the file anyway), or
  ensures the table and writes rows. Either is safe once "built" is a marker, not a row count.

### 3. Narrow the cold path: `ensure`, not `rebuild`

- Add `Index.ensure()` to the protocol (`indexes.py:81-96`):
  - `GraphIndex.ensure()`: no-op (boot keeps the graph current).
  - `SearchIndex.ensure()`: `build_lexical` if not built.
- `Retrieval.search` calls `self._indexes.ensure()`. `IndexSet` still owns the decision (the
  `retrieval.py:170-173` docstring wants that), and the graph is not rebuilt from a read verb.
- Run the verb's work in `asyncio.to_thread` and under the write scope when it may build.

### 4. Warm in the serve lifespan

Add a `search-warm` service next to the others in `serve.py` (`services = (...)`, `_lifespan`
at `serve.py:160`):

- Background task, never awaited before `yield` (the 30 s MCP handshake must not wait on it).
- Steps: take the write scope → `SearchIndex.ensure()` (lexical, seconds) → release → import
  and load the model (`embed._embedder._ensure_model()` in `to_thread`) → `embed_pending` in
  batches, taking the write scope per batch so writes interleave.
- Teardown: cancel with the other services before stores close (Invariant D order).
- This revises D6: lexical becomes eager and cheap, embeddings eager but backgrounded.
  The decision record should say so.

### 5. Not `ChangeEvent`

Hooking search to `ChangeEvent` is the wrong seam:

- It is post-commit and exists for job triggers (`core/events.py`, `services/jobs/scheduler.py:178`).
- It is deliberately not published for distilled writes (`routers/entity.py:276`) or overlay
  writes (`routers/meta.py:153`). A subscriber would miss those.
- The watcher already reconciles **and** publishes (`services/watcher.py:9`). A subscriber
  would index the same change twice.
- `IndexSet.apply` already covers every write path. The fix is in `update_file` and the marker,
  not in a new subscriber.

## Test ideas

Drive the write side with a spy on the `SearchWriter` protocol (`indexes.py:136-147`), as its
docstring invites. Use throwaway vaults under `tmp_path`.

1. **Cold lex never touches the model.** Monkeypatch `LocalEmbedder._ensure_model` (or
   `embed.embed_documents`) to raise. `search(mode="lex")` on a cold index returns hits.
2. **Create before first search is findable, and so are older files.** Seed a file on disk,
   create an entity through the verb, then `search(mode="lex")` returns both. This guards the
   marker trap in fix 2.
3. **Cold search does not rebuild the graph.** Spy `Index` in an `IndexSet`. Cold `search`
   calls `ensure` on search only, and `GraphIndex.rebuild` is never called.
4. **Empty vault does not loop.** Two `search` calls on an empty vault: one build, not two.
5. **Model/dim change forces a rebuild.** Write a different `built` marker. The next `ensure` rebuilds.
6. **Create never embeds inline.** With an index built, `entity.create` with `_ensure_model`
   patched to raise succeeds. The row exists with `emb IS NULL`. `embed_pending` fills it.
7. **Hybrid on a partly embedded index.** Rows with `emb = NULL` are excluded from `vec`. The
   lexical leg still returns them.
8. **Warm service.** Start the serve lifespan in-memory. `yield` is reached before the build
   finishes (handshake not blocked). After the task completes, the marker is set and the first
   `search` makes no build call.
9. **Event loop stays free.** While a cold `search` builds, a concurrent cheap verb (for example
   `graph.query`) completes. Guards the `to_thread` change.
