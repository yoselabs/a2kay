## Context

Identity in a2kay is a stable frontmatter `id` (ADR 0026); the `kay://entity/{kind}/{id}` URI is the opaque handle. But v0.1's link and identity plumbing predates that commitment:

- `graph_store.resolve(link_text)` runs `SELECT uri FROM node WHERE id = ? OR title = ?`. A `[[152]]` matches *any* node with id or title `152`. The real KB has project 152 **and** research 152 → two rows → the resolver correctly returns "ambiguous, leave pending", but there is no way to write an *unambiguous* link to one of them.
- `_id_for(captures, fm, path)` returns `captures.get("id")` (from the file path) **before** `fm.get("id")` (frontmatter). So the folder name, not the frontmatter, decides identity — an out-of-band `mv Projects/152-x Projects/153-x` silently re-keys the node to 153.
- `entity.move` supports `new_id`, and `_rewrite_referrers` rewrites referrers' *frontmatter* values old_id→new_id. It does **not** touch wikilinks, so under an id-anchored link model an id change would already break `[[kind/152]]` links.

The design (D3, D4) resolves all three: id-anchored links `[[kind/id|name]]`, frontmatter-id authority, and a move that relocates without re-identifying. §7's review pass ratified `kind/id` (not bare id) as canonical because bare ids collide across kinds.

Constraints: whole-tree `make check` (AGENTS.md §1); tests-first; verbs `async def` via `asyncio.run`; real vault read-only in tests. Change 1 already flipped foldering to composition; this change does not touch that.

## Goals / Non-Goals

**Goals:**
- Resolve `[[kind/id|name]]` to exactly one node by its `kay://` tail.
- Keep bare `[[id|name]]` working but only when globally unambiguous; ambiguity → pending, never auto-bound.
- Make the folder/path `id` authoritative over the frontmatter id in `_id_for`, numeric-canonical (`085` == `85`).
- Surface a path↔frontmatter id mismatch as a validation finding.
- Provide a display-name resync scan (anchor untouched).
- Make `entity.move` id-preserving relocation (drop `new_id` + `_rewrite_referrers`).
- Clarify `admin.export_vault` stays (not the rejected export).

**Non-Goals:**
- Re-identifying an entity (changing its id). Deferred to a future dedicated op that rewrites both frontmatter refs and wikilinks. Removed from `move`, not replaced here.
- Converting existing bare-id links in the vault to `kind/id` form — ad-hoc import-script concern, not a product feature.
- Fuzzy/semantic link resolution — unchanged (RapidFuzz enrichment stays where it is).
- Any change to gate posture, field validation, or composition (other changes).

## Decisions

### D-1: `kind/id` anchor is resolved by URI tail; bare id keeps the ambiguity-safe path
`resolve(link_text)` first tests whether `link_text` is a `kind/id` anchor (matches `^[a-z][a-z0-9_]*/.+$` and the kind is registered); if so it binds directly to `kay://entity/{kind}/{id}` when that node exists (exactly one, by construction). Otherwise it falls back to the existing `id OR title` match, which already returns "ambiguous → pending" for >1 row. So bare ids are unchanged in behavior; the `kind/id` form is the new unambiguous anchor.
- *Alternative rejected:* make bare id canonical. Ambiguous by construction in the real KB (152, 136 collide across kinds); the whole reason §7 chose `kind/id`.

### D-2: `_id_for` is folder/path-first, numeric-canonical (ADR 0032)
**Reversed from an earlier frontmatter-first draft, on real-KB data (see ADR 0032).** Order: `canonical_id(captures.get("id"))` → `canonical_id(fm.get("id"))` → `canonical_id(captures.get("slug"))` → `canonical_id(path.stem)`, where `canonical_id(x)` = `str(int(x))` for an all-digit id (padding-insensitive: `085` == `85`) and exact otherwise (slugs, `P095`). The folder is the clean, human-navigated source of truth; the frontmatter `id` is secondary. A slug rename does not touch the `{id}` capture, so identity (and id-anchored links) survive the common edit; only a deliberate renumber changes identity. A kind whose pattern captures no `{id}` falls through to the frontmatter id, then the slug.
- *Why not frontmatter-first:* it makes identity depend on the messiest field in the real KB (~70 folder/frontmatter disagreements), keying nodes on wrong ids (`42` instead of folder `52`). The folder is empirically reliable.

### D-3: folder↔frontmatter id mismatch is a validation finding
When a file's frontmatter id and its path-captured id disagree (on canonical form — padding-only is not a disagreement), emit an `id_mismatch` finding so the drift is visible and fixable. Because identity is now the **path** id, `node.id` already equals the path id — so the check compares the path id against the **raw frontmatter id** (re-read from the file / threaded through), not against `node.id`. Folder wins; the frontmatter id is flagged for cleanup. Warn by default (ratchet), escalatable per kind.
- *Alternative rejected:* silently ignore the stale frontmatter id. Import wants these surfaced (persons gain ids, `P`/`R` prefixes and genuine drifts like `42`@`052` cleaned).

### D-4: `move` becomes id-preserving; `_rewrite_referrers` deleted
`entity.move(kind, id, new_parent?, if_version?, force?)` — no `new_id`. It re-resolves the file_pattern with a new `parent_path` (or is a no-op relocation), relocates the file/folder, and reindexes. Because links are id-anchored and the id does not change, zero links or referrers need rewriting; `_rewrite_referrers` and `MoveResult.referrers_updated` are removed. `convert` (already id-preserving) is the model. Re-identifying an entity is a separate future operation (would rewrite frontmatter refs **and** wikilinks — the old rewrite did neither correctly).
- *Alternative rejected:* keep `new_id` and extend the rewrite to wikilinks. More surface + code for an operation stable-id says should be rare-to-never; defer it whole rather than half-support it.

### D-5: name-resync is a CLI-surfaced maintenance verb
A verb (sibling to `admin.reconcile`, CLI-only) scans wikilinks, and for each `[[anchor|name]]` whose resolved target's current title differs from `name`, rewrites the display portion — never the anchor. Idempotent; reports count of updated links. It is maintenance, not part of the write path (a stale display name is not a broken link).
- *Alternative rejected:* auto-resync on every write. Adds write-path cost for a cosmetic concern; batch/on-demand is the right cadence (design D4: "lazy, cosmetic").

## Risks / Trade-offs

- **The `_id_for` flip could change the real-vault node set.** → Read-only real-vault reindex before/after; node count and id set for project/research/adr must be stable (a change = a real path/frontmatter mismatch, which D-3 then reports). This is the load-bearing verification, mirroring Change 1's D-2.
- **A `kind/id` anchor whose kind segment collides with a real bare id** (e.g. a link `[[note/x]]` where `note` is both a kind and could be a title). → The anchor test requires the prefix to be a *registered kind* and the whole string to have the `kind/id` shape; a bare id containing no `/` never enters that branch. Ambiguous edge cases fall through to the pending-safe path.
- **Removing `new_id` breaks any caller using it.** → It is an internal/early API with no external consumers; the move spec scenario is updated. Re-id is documented as deferred.
- **Duplicated `_WIKILINK_RE` (validation.py + graph_indexer.py) drifting.** → Consolidate to one shared regex as part of this change (both must agree on the display-group capture).

## Migration Plan

1. Tests-first: `kind/id` resolution + bare-id-ambiguity; `_id_for` path-first + canonical + mismatch finding (path vs raw frontmatter id); move id-preserving; name-resync.
2. Implement resolver anchor branch, `_id_for` flip, mismatch finding, move simplification, name-resync verb; consolidate `_WIKILINK_RE`.
3. Real-vault read-only reindex: confirm node/id set stable under the `_id_for` flip; record any mismatch findings (should be ~0; investigate any that appear).
4. `make check` green whole-tree.
- **Rollback:** revert; the change is contained to resolve/indexer/validation/move + one new verb. No id/path/entity data is rewritten by the change itself.

## Open Questions

- Does the real vault contain any path↔frontmatter id disagreement today (which the flip would surface)? Expected none; confirmed by the read-only reindex during task work. If some exist, they are real data to report, not a blocker.
- Should the id-mismatch finding reuse an existing check name (e.g. `schema_drift`) or add a dedicated one (`id_mismatch`)? Leaning dedicated for clarity in `validate_vault` output; decided at implementation against the `CheckName` literal.
