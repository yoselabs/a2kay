# Tasks — timeline seeding, Archive skip, frontmatter search

Tests-first (AGENTS.md §2). Each section is independently landable. `make check` green + a fresh
`index_vault`/search rebuild is the gate.

## 1. Timeline seeding (D9)

- [ ] 1.1 Write failing tests: creating a project produces a `timeline.md` whose `## Log` names the
      project's `created` date (no literal `{{ created }}`, no bare `- Created.`); same for research.
- [ ] 1.2 Update `bootstrap/packs/kernel/templates/timeline.md` body to seed
      `- {{ created }} — Created.` under `## Log`.
- [ ] 1.3 Expose `created`/`updated` in the companion render context in `_compose_document`
      (`_entity_helpers.py`) so the placeholder resolves to the container's timestamp.
- [ ] 1.4 Confirm the existing "Committed writes stamp created/updated" behavior still holds (create
      preserves incoming `created`; the seeded entry uses that same value).
- [ ] 1.5 (Deferred, per design A-2) do NOT add update-driven timeline appends unless the user
      confirms; leave a note in `docs/backlog.md` for event-sourced timelines as future work.

## 2. `Archive/` skip (D7)

- [ ] 2.1 Write failing tests: a file under top-level `Archive/` yields no graph node and no search
      chunk; a deep `.../archive/...` folder is still indexed; existing dot-dir and `*.distilled.md`
      skips unchanged.
- [ ] 2.2 Add the top-level `Archive/` skip to `_iter_md_files` (`graph_indexer.py:60-73`), keyed on
      `rel.parts[0] == "Archive"`. Both indexers inherit it via `iter_indexable`.
- [ ] 2.3 Verify the search build (`search/index.py:81`, iterating `iter_indexable`) excludes
      `Archive/` with no separate change (it shares the walk).

## 3. Frontmatter/statement search chunks (Round 5)

- [ ] 3.1 Write failing tests: statement `content` is searchable and its hit `node_uri` equals
      `statement_uri(entity_uri, content)`; `title`/`aliases` are searchable via the entity's
      node_uri; body chunks unchanged; incremental `update_file` also emits the frontmatter chunks.
- [ ] 3.2 Lift the statement-frontmatter parse out of `graph_indexer._statement_specs` into a shared
      helper (e.g. `core/statements.py: iter_statement_specs(frontmatter)`); call it from both the
      graph indexer and the search indexer (one parse rule).
- [ ] 3.3 Extend `_chunk_rows` (`search/index.py:107-115`) to emit, after body chunks: one row per
      statement (text=content, node_uri=`statement_uri(...)`, line=frontmatter line) and a
      title/aliases row (node_uri=entity uri). No `search_chunks` schema change (per-row `node_uri`
      already exists).
- [ ] 3.4 Ensure the incremental path (`update_file`, `:126`) emits the same frontmatter chunks so
      an a2kay-written entity's statements are immediately searchable.

## 4. Gate

- [ ] 4.1 `make check` green (no carve-outs) — all new + existing timeline/walk/search tests pass.
- [ ] 4.2 Fresh `admin.reindex` on the real vault: `Archive/` content (if any) absent from graph +
      search; a statement's content is returned by `search`; a newly created container has a dated
      timeline.
- [ ] 4.3 Manual smoke: create a project → dated timeline; drop a file in `Archive/` → not indexed;
      search a known statement's phrase → hit joins to the statement node.
