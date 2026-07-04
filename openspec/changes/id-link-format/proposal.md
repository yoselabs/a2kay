## Why

Identity is the keystone of the node model (ADR 0026): a stable frontmatter `id`, not a path, is what a link, a backlink, and the future UI resolve. Two things in v0.1 contradict that. First, links have **no id-anchored form** — a `[[152]]` resolves by matching `id OR title` globally, and the real KB *collides across kinds* (project 152 and research 152, project 136 and research 136), so a bare id is ambiguous by construction (ADR 0030, amended). Second, the indexer derives a node's identity from the **path-captured** id *before* the frontmatter id (`_id_for`), so an out-of-band folder rename silently re-keys the node — exactly the failure stable-id exists to prevent (ADR 0026 keystone). This change makes links `[[kind/id|name]]` (id-anchored, unambiguous), makes the frontmatter id authoritative over the path, and makes a path↔frontmatter mismatch a visible finding rather than a silent re-key. Full rationale: `docs/design/node-model-architecture.md` §2 D3/D4 and §7 (review pass).

## What Changes

- **NEW canonical link anchor `[[kind/id|name]]`.** The resolver binds a link by its `kind/id` anchor (the `kay://entity/{kind}/{id}` tail) to exactly one node. `name` is display sugar. A **bare** `[[id|name]]` is still accepted but resolves **only while globally unambiguous**; when it is ambiguous (152 as both project and research) it stays a **pending edge**, never auto-bound to the wrong node.
- **BREAKING: frontmatter `id` is authoritative over the path-captured id.** `_id_for` precedence flips to frontmatter-first, so an out-of-band folder rename keeps a node's identity on reindex. A path↔frontmatter id **mismatch** becomes a validation finding (it should never happen; when it does, it is surfaced, not silently resolved to the path).
- **BREAKING: `entity.move` becomes id-preserving relocation.** `move` changes an entity's location (`new_parent`) but **not** its id: the `new_id` parameter and the referrer-frontmatter-rewrite machinery (`_rewrite_referrers`) are **removed**. Under id-anchored links a relocation touches zero links, so the rewrite is dead code; and re-identifying a node would break every `[[kind/id]]` link to it (which the old rewrite never handled anyway — it only touched frontmatter refs). Re-identifying an entity is deferred to a future dedicated operation that rewrites both frontmatter refs and wikilinks.
- **Name-resync scan.** A maintenance verb re-syncs stale display `name`s in `[[kind/id|name]]` links to the current title of the resolved target, without touching the anchor or link integrity.
- **`admin.export_vault` stays.** It is a plain-folder snapshot (exit-cost defense), **not** the rejected OKF path-link export — clarified so it is not removed by mistake.

## Capabilities

### New Capabilities
- `id-links`: the canonical `[[kind/id|name]]` link anchor, its resolution semantics (kind/id exact-bind; bare-id binds only when globally unambiguous; ambiguity → pending, never auto-resolved), and the display-name resync scan.

### Modified Capabilities
- `graph-index`: node identity derivation makes the **frontmatter `id` authoritative** over the path-captured id (`_id_for` precedence flip), so out-of-band folder renames preserve identity.
- `entity-crud`: `entity.move` becomes id-preserving relocation — `new_id` and referrer-frontmatter rewriting are removed; a move re-resolves the file_pattern for a new location only.
- `validation-service`: a **path↔frontmatter id mismatch** is reported as a validation finding.

## Impact

- **Code:** `services/graph_store.py` (`resolve` accepts `kind/id` anchors; bare id stays ambiguity-safe), `services/graph_indexer.py` (`_id_for` frontmatter-first; shared `_WIKILINK_RE` already captures the display group), `services/validation.py` (id-mismatch finding; consolidate the duplicated `_WIKILINK_RE`), `routers/entity.py` + `routers/_entity_helpers.py` (drop `new_id`/`_rewrite_referrers` from `move`), a name-resync verb (CLI-surfaced, sibling to `admin.reconcile`), `routers/responses.py` (MoveResult drops `referrers_updated`).
- **Data / migration:** no id or path rewrites. Existing `[[id]]` links keep resolving while unambiguous; where a bare id is ambiguous it becomes pending (visible), not mis-bound. Converting existing links to the `kind/id` form is an ad-hoc script concern (import tooling), out of scope here.
- **Dependencies:** none new.
- **Surface:** `move` loses `new_id` (BREAKING); a name-resync verb is added (CLI). Resolution semantics change is internal.
- **Breaking:** `entity.move(new_id=…)` is removed; `MoveResult.referrers_updated` is removed; the `_id_for` precedence flip changes which id wins on a genuine path/frontmatter disagreement (surfaced as a finding). All three are intended and align with the ratified identity model.
