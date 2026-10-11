---
id: 0032
title: Identity is the folder/path id, numeric-canonical; frontmatter id is secondary
statement: A node's identity is the folder/path id, numeric-canonical (085 = 85); the id is written once, in the name when the pattern has an {id} slot, otherwise in frontmatter.
concerns: [node-model]
status: accepted
decided_by: owner
updated: 2026-09-26
---

# 0032 — Identity is the folder/path id, numeric-canonical; frontmatter id is secondary

## Decision

The **folder/path `{id}` capture is authoritative**, **canonicalized** so an all-digit id keys on its unpadded integer form (`085` and `85` are one identity) while a non-numeric id (a slug, or a letter-prefixed `P095`) is matched exactly. Per [[0036-file-layout-is-the-file-storage-rendering]] the id is **written once**: in the name when the kind's `file_pattern` has an `{id}` slot (no frontmatter copy), otherwise in frontmatter. An out-of-band folder **renumber** re-identifies the node.

Why: in the real vault the folder is the clean, human-navigated source of truth while the frontmatter id is where drift actually accumulated (padding, `P`/`R` prefixes, and genuine errors like `id: 42` in folder `052`), and a **slug** rename does not touch the `{id}` capture so id-anchored links stay stable across the common edit — only a deliberate renumber (which *is* an identity change) moves identity.

## Context

Dogfooding the real KB drove this. Frontmatter-first `_id_for` (an earlier draft) made identity depend on the messiest field: ~70 folder/frontmatter disagreements, most padding-only (`85` vs `085`), some `P095`/`R150` prefixes, and 3 genuine number drifts (`id: 42` @ folder `052`; `id: 60` @ folder `074`). The user navigates by folders and keeps them consistent; the frontmatter id is invisible metadata that drifted. So the folder is the reliable key.

## Consequences

- `_id_for` precedence is **path-capture → frontmatter → slug → stem**, each canonicalized (`canonical_id`: `str(int(x))` for all-digit, else exact). A kind whose pattern captures no `{id}` falls through to the frontmatter id, then the slug — unchanged.
- Numeric ids are **padding-insensitive** everywhere: node identity, `[[kind/id]]` / bare `[[id]]` resolution, and the mismatch check. Non-numeric ids are exact.
- The `id_mismatch` finding compares the **path id** against the raw **frontmatter id** (not against `node.id`, which now *is* the path id); folder wins, frontmatter is flagged for cleanup. Padding-only differences are not flagged. It applies to legacy files that still carry `id:`; ADR 0036 strips it in a supervised migration.
- Import assigns/normalizes ids (persons "gain an id at import"; `P`/`R` prefixes and padding are normalized) — an import-script concern, not the engine's.

## Rejected

- **Frontmatter-primary** (org-roam/Dendron UUID model) — survives folder renumbers, but makes identity depend on the least-reliable field in the real KB, producing wrong identities and ~70 mismatches. The folder is empirically the reliable key.
- **Padding-sensitive exact-string ids** — simplest, but would treat `85` and `085` as different nodes and break bare `[[085]]` links; the user's ids are incremental integers, so numeric semantics are correct.

## Note

This reverses the "frontmatter id is the keystone" language in `docs/design/node-model-architecture.md` §2 D3 (now revised to match) and refines the link model in [[0030-id-canonical-links-no-export]]. Delivered by change `id-link-format`.

## History

- 2026-07-04: decided (owner). Folder/path `{id}` authoritative and numeric-canonical; revised the frontmatter-primary stance drafted in design §2 D3. Original clause: the frontmatter `id` stays as a secondary, re-syncable field, a folder-vs-frontmatter disagreement is surfaced as an `id_mismatch` finding (folder wins).
- 2026-09-26: revised by [[0036-file-layout-is-the-file-storage-rendering]]: the frontmatter id is no longer a secondary copy for kinds whose name carries an `{id}` slot; the id is written once, and a supervised migration strips `id:` from existing numbered files. `id_mismatch` keeps reporting them until then.
