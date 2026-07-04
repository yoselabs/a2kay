# ADR 0032 — Identity is the folder/path id, numeric-canonical; frontmatter id is secondary

**Date:** 2026-07-04
**Status:** Accepted (revises the frontmatter-primary stance drafted in design §2 D3)
**Y-statement:** In the context of deriving a node's stable identity when a `file_pattern` embeds an `{id}` in the folder *and* the frontmatter carries an `id:` field — which can disagree in hand-authored/imported data — facing the choice between frontmatter-authoritative (the org-roam/Dendron UUID model) and folder/path-authoritative, we decided the **folder/path `{id}` capture is authoritative**, **canonicalized** so an all-digit id keys on its unpadded integer form (`085` and `85` are one identity) while a non-numeric id (a slug, or a letter-prefixed `P095`) is matched exactly, with the **frontmatter `id` as a secondary, re-syncable field** and a folder-vs-frontmatter disagreement surfaced as an `id_mismatch` finding (folder wins), accepting that an out-of-band folder **renumber** re-identifies the node, because in the real vault the folder is the clean, human-navigated source of truth while the frontmatter id is where drift actually accumulated (padding, `P`/`R` prefixes, and genuine errors like `id: 42` in folder `052`), and a **slug** rename does not touch the `{id}` capture so id-anchored links stay stable across the common edit — only a deliberate renumber (which *is* an identity change) moves identity.

## Context
Dogfooding the real KB drove this. Frontmatter-first `_id_for` (an earlier draft) made identity depend on the messiest field: ~70 folder/frontmatter disagreements, most padding-only (`85` vs `085`), some `P095`/`R150` prefixes, and 3 genuine number drifts (`id: 42` @ folder `052`; `id: 60` @ folder `074`). The user navigates by folders and keeps them consistent; the frontmatter id is invisible metadata that drifted. So the folder is the reliable key.

## Consequences
- `_id_for` precedence is **path-capture → frontmatter → slug → stem**, each canonicalized (`canonical_id`: `str(int(x))` for all-digit, else exact). A kind whose pattern captures no `{id}` falls through to the frontmatter id, then the slug — unchanged.
- Numeric ids are **padding-insensitive** everywhere: node identity, `[[kind/id]]` / bare `[[id]]` resolution, and the mismatch check. Non-numeric ids are exact.
- The `id_mismatch` finding compares the **path id** against the raw **frontmatter id** (not against `node.id`, which now *is* the path id); folder wins, frontmatter is flagged for cleanup. Padding-only differences are not flagged.
- Import assigns/normalizes ids (persons "gain an id at import"; `P`/`R` prefixes and padding are normalized) — an import-script concern, not the engine's.

## Rejected
- **Frontmatter-primary** (org-roam/Dendron UUID model) — survives folder renumbers, but makes identity depend on the least-reliable field in the real KB, producing wrong identities and ~70 mismatches. The folder is empirically the reliable key.
- **Padding-sensitive exact-string ids** — simplest, but would treat `85` and `085` as different nodes and break bare `[[085]]` links; the user's ids are incremental integers, so numeric semantics are correct.

## Note
This reverses the "frontmatter id is the keystone" language in `docs/design/node-model-architecture.md` §2 D3 (now revised to match) and refines the link model in [[0030-id-canonical-links-no-export]]. Delivered by change `id-link-format`.
