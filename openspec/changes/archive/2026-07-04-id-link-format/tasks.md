## 1. kind/id anchor resolution (tests-first)

- [x] 1.1 Write tests: `[[research/152|name]]` binds to `kay://entity/research/152` even when project 152 exists; display name never affects resolution; a `kind/id` anchor with an unregistered kind falls through to the bare path
- [x] 1.2 Extend `graph_store.resolve` with a `kind/id`-anchor branch (registered-kind prefix + node exists → bind directly); keep the existing `id OR title` fallback for bare refs
- [x] 1.3 Write tests: ambiguous bare `[[152]]` (project+research) stays pending, never auto-bound; unambiguous bare id still resolves (regression of ADR 0006 posture)

## 2. Frontmatter-id authority (D-2)

- [x] 2.1 Write test: a node with frontmatter `id` keeps that id when its folder is renamed out-of-band and the vault is reindexed; a light kind without frontmatter id still derives id from the path
- [x] 2.2 Flip `_id_for` precedence to frontmatter-first (`fm.id` → `captures.id` → `captures.slug` → stem) in `services/graph_indexer.py`
- [x] 2.3 Real-vault read-only reindex: confirm node count + id set for project/research/adr are stable under the flip (a change = a genuine mismatch, expected ~none)

## 3. Path↔frontmatter id-mismatch finding (D-3)

- [x] 3.1 Write tests: a file whose frontmatter id disagrees with its path id produces a `validate_vault` finding naming both ids (warn by default); matching ids produce none
- [x] 3.2 Add the mismatch check (dedicated `id_mismatch` check name on `CheckName`, or documented reuse) in `services/validation.py`; frontmatter id stays authoritative
- [x] 3.3 Ensure the finding flows through the existing severity model and appears in `graph.validate_vault()`

## 4. Move becomes id-preserving (D-4)

- [x] 4.1 Write tests: `entity.move(new_parent=…)` relocates + preserves id + inbound `[[kind/id]]` links still resolve with zero referrer rewrites; `move` has no `new_id` parameter
- [x] 4.2 Remove `new_id` from `entity.move`; remove `_rewrite_referrers` and `MoveResult.referrers_updated`; move re-resolves file_pattern for the new location only
- [x] 4.3 Update/prune tests that exercised `new_id`/referrer rewrite (the old "rename project updates referrer frontmatter" scenario is replaced by the id-preserving one)

## 5. Name-resync verb (D-5)

- [x] 5.1 Write tests: resync rewrites `[[research/152|Old]]` → `[[…|New Title]]` (anchor untouched, edge still resolves); idempotent (second run updates zero)
- [x] 5.2 Implement a CLI-surfaced name-resync verb (sibling to `admin.reconcile`): scan wikilinks, rewrite stale display name to the resolved target's current title, report count; never on the write path

## 6. Consolidation + gate

- [x] 6.1 Consolidate the duplicated `_WIKILINK_RE` (validation.py + graph_indexer.py) into one shared regex, both agreeing on the display-group capture
- [x] 6.2 Confirm `admin.export_vault` (plain snapshot) is untouched and documented as not the rejected export (a comment/docstring note is enough)
- [x] 6.3 `make check` green whole-tree (AGENTS.md §1); `openspec validate id-link-format --strict` clean; real-vault reindex from task 2.3 clean
