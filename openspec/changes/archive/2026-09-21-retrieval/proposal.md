## Why

`entity.list` answers a question the index already holds by walking the filesystem. Every
field it returns — uri, type, id, title, path — is a `node` column, and to produce them it
`rglob`s every `.md` in the vault, pattern-matches each path, and parses the frontmatter of
each row it keeps. That is O(vault) disk reads and YAML parses per page.

It also disagrees with `graph.query` while doing it. The list verb derived an entity's id
as `frontmatter["id"] or path.stem`; the indexer derives it from the path capture,
canonicalized. For a folder `085` whose frontmatter says `85`, the two verbs returned
different ids for the same entity — and ADR 0032 says the folder wins.

Around it, the read path is scattered the same way the write path was before the entity
store:

- `GraphRouter` holds the `GraphStore`, and `SearchRouter` holds the `SearchStore`.
- `core/cursor.py` — a wire module — encodes what is a database ordering key.
- The RapidFuzz suggestion pass on broken refs lives in the router that displays it.
- The search verb decides for itself whether the index is cold and builds it, which is a
  third place that knows how to build an index, beside `reconcile` and `admin.reindex`.

## What Changes

- **`Retrieval`** holds the graph and search stores and answers every question that does
  not need a document opened. It holds **no vault root** — a module with no path cannot
  read a file by accident. That is the invariant that makes the split real rather than a
  naming convention.
- **`entity.list` is reimplemented over it** and opens no file. Ordering moves to
  `node.path`, which is the order the filesystem walk produced, so a cursor a caller is
  already holding still resumes in the right place.
- **`graph.query`, `graph.broken_refs` and `search` delegate.** The routers stop holding
  stores; cursor encoding and fuzzy suggestion move behind the seam.
- **`GraphStore.query_nodes` gains `order_by`** (`uri` | `path`). `path` is a node column,
  so the second ordering costs nothing.
- **The cold-index build moves behind `IndexSet`**, removing the third build entry point.
- **One `Retrieval` is composed in `build_components`** and shared by all three routers,
  like every other handle.

## Impact

- No verb signature changes and no wire change. `entity.list` returns the same shape.
- **One behaviour change, and it is a fix**: `entity.list` now reports the path-derived id,
  so it agrees with `graph.query`. Pinned by a differential test that runs both verbs over
  one vault.
- `frontmatter_io` allowlist: `a2kay.routers.entity` is gone — no router on the entity path
  touches markdown I/O any more.
- `[tool.ruff.lint.flake8-type-checking]` gains `runtime-evaluated-decorators`: verb
  derivation builds each tool's output model from the return annotation at import time, so
  a return type behind `TYPE_CHECKING` is a startup `NameError`, not a lint opinion.
- Specs touched: `entity-crud`. Bead: `a2kay-641.3`.
