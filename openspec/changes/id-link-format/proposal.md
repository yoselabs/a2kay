## Why

Identity is the keystone of the node model, and two things in v0.1 undercut it. First, links have **no id-anchored form** — a `[[152]]` resolves by matching `id OR title` globally, and the real KB *collides across kinds* (project 152 and research 152, project 136 and research 136), so a bare id is ambiguous by construction (ADR 0030, amended). Second, node identity and links are not **numeric-canonical**: the real KB's folders are zero-padded (`085`) while frontmatter ids are bare (`85`), and there is no rule making them one identity. This change makes links `[[kind/id|name]]` (id-anchored, unambiguous), makes the **folder/path id authoritative** with **numeric canonicalization** (`085` == `85`; ADR 0032), and makes a folder-vs-frontmatter id disagreement a visible finding (folder wins, frontmatter flagged for cleanup). Full rationale: `docs/design/node-model-architecture.md` §2 D3/D4 and ADR 0032.

## What Changes

- **NEW canonical link anchor `[[kind/id|name]]`.** The resolver binds a link by its `kind/id` anchor (the `kay://entity/{kind}/{id}` tail) to exactly one node. `name` is display sugar. A **bare** `[[id|name]]` is still accepted but resolves **only while globally unambiguous**; when it is ambiguous (152 as both project and research) it stays a **pending edge**, never auto-bound to the wrong node.
- **Folder/path `id` is authoritative, numeric-canonical (ADR 0032).** `_id_for` order is path-capture → frontmatter → slug → stem, each canonicalized so an all-digit id keys on its unpadded integer (`085` == `85`); non-numeric ids (slugs, `P095`) are exact. A folder-vs-frontmatter id **disagreement** becomes an `id_mismatch` finding — the folder wins, the frontmatter id is flagged for cleanup. A slug rename keeps the `{id}` capture (links stay valid); only a deliberate renumber changes identity.
- **BREAKING: `entity.move` becomes id-preserving relocation.** `move` changes an entity's location (`new_parent`) but **not** its id: the `new_id` parameter and the referrer-frontmatter-rewrite machinery (`_rewrite_referrers`) are **removed**. Under id-anchored links a relocation touches zero links, so the rewrite is dead code; and re-identifying a node would break every `[[kind/id]]` link to it (which the old rewrite never handled anyway — it only touched frontmatter refs). Re-identifying an entity is deferred to a future dedicated operation that rewrites both frontmatter refs and wikilinks.
- **Name-resync scan.** A maintenance verb re-syncs stale display `name`s in `[[kind/id|name]]` links to the current title of the resolved target, without touching the anchor or link integrity.
- **`admin.export_vault` stays.** It is a plain-folder snapshot (exit-cost defense), **not** the rejected OKF path-link export — clarified so it is not removed by mistake.

## Capabilities

### New Capabilities
- `id-links`: the canonical `[[kind/id|name]]` link anchor, its resolution semantics (kind/id exact-bind; bare-id binds only when globally unambiguous; ambiguity → pending, never auto-resolved), and the display-name resync scan.

### Modified Capabilities
- `graph-index`: node identity derivation makes the **folder/path `id` authoritative** over the frontmatter id, numeric-canonical (`_id_for` order path→frontmatter→slug→stem, canonicalized), so padded folders and bare frontmatter ids are one identity and slug renames preserve identity.
- `entity-crud`: `entity.move` becomes id-preserving relocation — `new_id` and referrer-frontmatter rewriting are removed; a move re-resolves the file_pattern for a new location only.
- `validation-service`: a **path↔frontmatter id mismatch** is reported as a validation finding.

## Impact

- **Code:** `services/graph_store.py` (`resolve` accepts `kind/id` anchors; bare id stays ambiguity-safe), `services/graph_indexer.py` (`_id_for` path-first + `canonical_id`; `id_mismatches` compares path id vs raw frontmatter id; shared `WIKILINK_RE`), `services/validation.py` (id-mismatch finding; consolidate the duplicated `_WIKILINK_RE`), `routers/entity.py` + `routers/_entity_helpers.py` (drop `new_id`/`_rewrite_referrers` from `move`), a name-resync verb (CLI-surfaced, sibling to `admin.reconcile`), `routers/responses.py` (MoveResult drops `referrers_updated`).
- **Data / migration:** no id or path rewrites. Existing `[[id]]` links keep resolving while unambiguous; where a bare id is ambiguous it becomes pending (visible), not mis-bound. Converting existing links to the `kind/id` form is an ad-hoc script concern (import tooling), out of scope here.
- **Dependencies:** none new.
- **Surface:** `move` loses `new_id` (BREAKING); a name-resync verb is added (CLI). Resolution semantics change is internal.
- **Breaking:** `entity.move(new_id=…)` is removed; `MoveResult.referrers_updated` is removed; the `_id_for` precedence flip changes which id wins on a genuine path/frontmatter disagreement (surfaced as a finding). All three are intended and align with the ratified identity model.
