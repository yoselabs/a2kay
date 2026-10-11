---
id: 0029
title: Two-layer validation — JSON Schema for fields + ontology rules; save-time + sync-gate + ratchet
statement: Validate fields with JSON Schema and ontology structure with a2kay's own rules, at a write-time gate and a sync-gate, with a ratchet for legacy drift; reads never block.
concerns: [ontology]
status: accepted
decided_by: owner
updated: 2026-07-03
---

# 0029 — Two-layer validation — JSON Schema for fields + ontology rules; save-time + sync-gate + ratchet

## Decision

In the context of validating both entity frontmatter and the ontology itself, facing the choice between a single custom validator, whole-schema-as-JSON-Schema, warn-only, or hard-block-every-save, we decided to **split validation into two layers** — **field values validated by JSON Schema** (the `jsonschema` library; handles types, nested objects, enums, formats; the meta-schema is itself a JSON Schema) and **ontology structure** (`file_pattern`, cardinality, composition, referential integrity) validated by a2kay's own rules — enforced at a **write-time gate** (mediated writes) plus a **sync-gate** (out-of-band writes), with **ratcheting** (baseline legacy drift, hard-fail only new violations) and **reads that never block**, accepting the one new dependency and the custom ontology layer, because JSON Schema is the robust well-tooled standard for the field layer (reinventing it is waste) while nothing standard expresses the ontology structure (the moat), and the two gates cover the two writer classes — save-time for API/UI, sync-time for out-of-band Obsidian/git edits (the same out-of-band bet as stable-ID) — while no mature PKM hard-blocks every save (it traps you mid-edit on legacy data).

## Context

Research pressure-test verdict: the strict/typed goal is right (leniency is a documented graveyard), but block-on-every-save is warned against by every mature system; the resolution is hard-gate-at-commit + warn-at-edit + ratchet. This is also the user's own "sync step is the compliance checkpoint" instinct, promoted to primary.

## Rejected

- **Warn-only (v0.1 default)** — drift accumulates untracked; downstream tools can't trust the schema.
- **Block-every-save** — traps you mid-edit on legacy; no mature PKM does it.
- **Whole-schema-as-JSON-Schema** — cannot express `file_pattern`/cardinality/relations; JSON Schema is used *only* for fields + the meta-schema.

Full analysis: `docs/design/node-model-architecture.md` §2 D8.

## History

- 2026-07-03: decided (owner). Two-layer validation; refines the warn-default posture of the v0.1 validation service.
