## Why

Three small engine gaps block the precious-content migration from landing cleanly (decisions
D7, D9, and the Round-5 frontmatter-search gap in `ontology-decisions.md`):

- **Hollow timelines (D9).** Every project/research ships a `timeline.md` that is a static
  `- Created.` stub with no date and no interpolation — so all sampled timelines read identical
  and empty. A timeline should at least record *when* its container was created.
- **No archive quarantine (D7).** Everything not absorbed into the ontology is destined for a
  visible top-level `Archive/` folder, but the vault walk indexes every non-dot `.md`, so
  `Archive/` content would pollute the graph and search. It needs to stay user-visible yet
  index-invisible.
- **Frontmatter is unsearchable (Round 5).** Hybrid search indexes only entity **bodies**
  (`search/index.py:115`). But the knowledge lives in frontmatter — each reified `statement`'s
  `content`, plus titles/aliases. Statement text is currently not full-text searchable.

These are the last engine bits the resolved ontology decisions call for; the `k_source` /
`migration_status` and per-register `status_vocab` conventions (D10) need **no** engine work —
they ride the generic `node_prop` projection already.

## What Changes

- **Timeline seeded with a dated entry (D9).** Replace the static `- Created.` stub with a
  template that seeds a dated first log entry from the container's `created` timestamp, and make
  `created`/`updated` available to the companion-timeline render so the date actually lands. A
  freshly created project/research gets a real, dated timeline instead of an empty scaffold.
  (Richer event-sourced timelines — appending on child milestones/status changes — are explicitly
  deferred; see design.)
- **`Archive/` skip in the shared walk (D7).** Add a single skip rule to `iter_indexable`
  (`_iter_md_files`) so a top-level `Archive/` folder is excluded from the vault walk. Because the
  graph and search indexers share this one walk, both inherit the skip; `Archive/` stays visible
  in the working tree and git, invisible to graph and search.
- **Statement/title/alias frontmatter search chunks (Round 5).** Extend search chunking to emit,
  in addition to body chunks, one chunk per reified `statement` carrying the statement's **own**
  `node_uri` (computed from files via `statement_uri(subject_uri, content)`), plus the entity's
  `title` and `aliases`. Statement content becomes full-text searchable and each hit graph-joins
  to its statement node. No search schema change — the chunk table already has a per-row
  `node_uri` column.

## Capabilities

### New Capabilities
<!-- none — three modifications to existing behavior -->

### Modified Capabilities
- `bootstrap-ontology`: the shipped `timeline` template seeds a dated first entry instead of a
  static stub.
- `entity-crud`: creating a container renders its companion `timeline` with the container's
  `created` date available, so the seeded entry is dated.
- `graph-index`: the shared vault walk excludes a top-level `Archive/` folder from indexing.
- `vault-search`: search chunking excludes `Archive/`, and additionally indexes each reified
  statement's `content` (carrying the statement `node_uri`) and the entity's title/aliases.
- `vault-layout`: a top-level `Archive/` folder is a recognized, retained-but-never-indexed vault
  root location.

## Impact

- **Code**: `src/a2kay/bootstrap/packs/kernel/templates/timeline.md` (template),
  `src/a2kay/routers/_entity_helpers.py` (`_compose_document` render context exposes
  `created`/`updated`), `src/a2kay/services/graph_indexer.py` (`_iter_md_files` Archive skip),
  `src/a2kay/services/search/index.py` (`_chunk_rows` emits frontmatter/statement chunks; reuse
  `statement_uri` + statement-parse). No new dependencies.
- **Data**: no vault data changes; both indexes rebuild from files (`admin.reindex`). Existing
  hollow timelines are unchanged on disk (they re-seed only when recreated); backfill of real
  timelines is Projects-side remediation, out of scope here.
- **Tests**: `tests/routers/test_entity_router.py` (dated timeline on create),
  `tests/services/test_graph_indexer.py` (Archive skip in walk),
  `tests/services/search/` (statement/title chunks; Archive excluded).
