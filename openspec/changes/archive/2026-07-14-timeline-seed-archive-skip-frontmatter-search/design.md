# Design — timeline seeding, Archive skip, frontmatter search

Three independent, small engine changes bundled per the `ontology-decisions.md` "engine change"
crystallization (items 4/5/6). They share nothing but the migration that consumes them, so tasks
are sectioned and independently landable.

## A. Timeline seeding (D9)

### Current state
The `timeline` kind (`bootstrap/packs/kernel/ontology/timeline.yml`, `file_pattern
{parent_path}/timeline.md`, `shape leaf`) ships the template
`bootstrap/packs/kernel/templates/timeline.md`:

```
---
type: timeline
---
# Timeline

## Log

- Created.
```

It is emitted as a companion on container create: `entity.create` → `_emit_companions`
(`_entity_helpers.py:209-223`) → `_compose_document` (`:158-182`), which **does** stamp
`created`/`updated` into frontmatter but renders the body only through `{{ }}` substitution
(`render`, `:35-37`). The template has no placeholders, so the date never reaches the body — every
timeline reads `- Created.`

### Decision A-1: seed a dated entry via the existing render path
Change the template body to seed a dated first entry:

```
## Log

- {{ created }} — Created.
```

and ensure `_compose_document`'s render context exposes `created` (and `updated`) so the
substitution lands. The companion timeline is composed at the same moment as its container, so its
`created` equals the container's creation instant — the dated entry is correct. This is the whole
D9 engine fix: a real, dated timeline instead of empty scaffold, using machinery that already
exists.

### Decision A-2 (open, recommended): defer event-sourced timelines
"Seed from `created`/**`updated`** events going forward" could mean auto-appending a timeline
entry on every subsequent update. **Recommended: do NOT.** Appending on every frontmatter touch is
noise; appending on child-milestone events (a new decision, a stage opening) is a separate,
larger feature (write-amplification to the parent timeline, idempotency on reindex, which child
types count). D9's named problem is *hollow* timelines — a dated seed entry solves that. Richer
event-sourced timelines are noted as future work, out of this change.

> **User confirmation point.** If you want update-driven appends now, say so and I'll add an
> `entity-crud` requirement for it; otherwise Change 3 ships seed-on-create only.

## B. `Archive/` skip (D7)

### Current state
One shared walk: `_iter_md_files(vault)` (`graph_indexer.py:60-73`), publicly aliased
`iter_indexable` (`:76-78`, documented "graph + search build the same set"). The search indexer
has no walk of its own — `SearchStore.build` iterates `iter_indexable` (`search/index.py:81`).
Current skips: dot-dirs (`rel.parts[:-1]` any part starting `.` — covers `.a2kay/`, `.git/`,
`.attachments/`) and `*.distilled.md`. No `Archive/` skip.

### Decision B-1: one skip rule at the shared walk
Add to `_iter_md_files`: skip when `rel.parts[0] == "Archive"` (top-level `Archive/` only, so an
entity legitimately named "archive" deeper in the tree is unaffected). Both indexers inherit it
from the single walk. `Archive/` stays in the working tree and git (user-visible), invisible to
graph and search. Normative home: `vault-layout` (the root-folder statement); reflected in
`graph-index` (walk excludes it) and `vault-search` (chunking excludes it, alongside distilled
overlays).

## C. Frontmatter/statement search chunks (Round 5)

### Current state
`_chunk_rows` (`search/index.py:107-115`) chunks `doc.body` **only**; `doc.frontmatter` is read
solely to resolve `(node_uri, type)` at `:114`. Chunk table
`search_chunks(cid, node_uri, type, file, line, body, emb)` already carries a **per-row
`node_uri`** — attaching a different node_uri to a chunk is just emitting another row. Critical
constraint: the search indexer has **files only, no graph handle** (`build(vault, schemas)`,
`update_file(vault, rel, schemas)` — no `GraphStore`).

### Decision C-1: emit frontmatter chunks from files, reusing `statement_uri`
For each entity, in addition to body chunks, emit:

- **One chunk per reified statement** — text = the statement's `content`; `node_uri` =
  `statement_uri(subject_uri, content)` (`core/uri.py`, the same function
  `graph_indexer.py:487`/`:297` uses), so the search hit graph-joins to the statement node the
  graph indexer independently creates. `line` = the entity's frontmatter line (statements have no
  body span); acceptable — the hit resolves by `node_uri`, and `file` points at the entity.
- **Title + aliases chunks** (or one small combined chunk) — text = `title` and each `alias`;
  `node_uri` = the entity's own node_uri. Makes identity strings keyword/vector matchable.

The statement parse is currently only in `graph_indexer._statement_specs` (`:463-495`). To avoid
divergence, **lift the statement-frontmatter parse into a shared helper** (e.g.
`core/statements.py: iter_statement_specs(frontmatter)`) that both the graph indexer and the
search indexer call — the parse rule (non-list → skip; entry needs non-empty string `content`)
lives once. This is a small refactor that keeps the two consumers honest.

### Decision C-2: no schema change, incremental path included
The per-row `node_uri` column already exists, so no `search_chunks` schema change. The incremental
`update_file` path (`search/index.py:126`) must emit the same frontmatter chunks so an
a2kay-written entity's statements are immediately searchable (matching the existing "search stays
fresh on a2kay writes" requirement).

## Risks

- **A**: if the render context can't expose `created` without a broader change, fall back to a
  minimal template that a create-path post-step fills; but the timestamp is already computed in
  `_compose_document`, so exposing it to `render` is a one-line context addition.
- **C**: statement-chunk `line` is coarse (frontmatter line, not a per-statement span). Acceptable —
  `node_uri` is the join key; a future refinement could compute the statements-block line offset.
- **C**: duplicating statement content into search grows the index modestly. Bounded by statement
  count; statements are short. Deleting/re-indexing an entity already replaces all its chunks
  (incremental path), so statement chunks stay consistent.
