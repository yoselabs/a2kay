---
id: 0027
title: Structure follows cardinality; container-folders are not nodes; the human-legibility law
statement: The parent kind declares each child kind's cardinality (1 or n); that drives validation and foldering (card-n gets a folder); container folders are never nodes, under a human-legibility law.
concerns: [node-model]
status: accepted
decided_by: owner
updated: 2026-07-03
---

# 0027 — Structure follows cardinality; container-folders are not nodes; the human-legibility law

## Decision

In the context of how a2kay decides when a child kind gets its own folder versus sitting as a flat file, facing the choice between declaring folders explicitly, assuming-all-many (auto-folder every kind), or dynamic promotion, we decided the **parent kind declares its *composition*** (each child kind → cardinality `1` vs `n`, via the existing `required_relations`/`allowed_relations`), and this single property drives validation (a `card-1` kind rejects a 2nd instance), foldering (`card-1` → flat file; `card-n` → folder baked into `file_pattern`, materializing on the first child), and AI intent — while **container-folders are pure filesystem organization, never nodes** at any level (root `Projects/` for the same reason a project has `stages/`), all governed by a **hard human-legibility law**: the structure must be comfortable for the AI *and* understandable by a human opening the vault in Obsidian; accepting that we must declare cardinality per child kind, because it is the one knob that reconciles "no chaos" (many-without-a-folder) with "no explosion" (single-with-a-folder, which is human-illegible), and the relationship *direction* is always many-to-one so it is never declared — only the *count* varies.

**Clarifications (review pass, 2026-07-03, user-ratified).** (1) **One mechanism only** — the child-side `cardinality_per_instance_per_parent` field is subsumed by parent-declared composition. (2) The legibility law covers **structure and text** (folders a human would build, readable filenames, plain markdown), *not* tool-native navigation — Obsidian is a read lens, not a compatibility target; id-anchored links ([[0030-id-canonical-links-no-export]]) are readable but not clickable there, and that is accepted.

## Context

The user's absolute constraint: a folder for every kind (`purchase-lists/`, `profiles/`, `stages/`) "destroys my precious Obsidian knowledge." Cardinality-driven foldering yields the layout a human would build by hand — flat files for singular things, a folder only where there are genuinely many.

## Rejected

- **Assume-all-many + auto-folder every kind** — folder explosion; human-illegible.
- **Assume-all-single** — chaos; multiples have no home.
- **Dynamic fold-on-2nd** (flat single → move into folder when a 2nd appears) — deferred to backlog; eager-by-cardinality is simpler and consistent (git doesn't persist empty folders, so "eager" = "on first child").
- **Grouping folders as nodes** — over-noding; an empty container node carries no knowledge.

## Amendment (2026-07-03, review pass)

Two clarifications, user-ratified: (1) **one mechanism only** — the child-side `cardinality_per_instance_per_parent` field is subsumed by parent-declared composition; (2) the legibility law covers **structure and text** (folders a human would build, readable filenames, plain markdown), *not* tool-native navigation — Obsidian is a read lens, not a compatibility target; id-anchored links ([[0030-id-canonical-links-no-export]]) are readable but not clickable there, and that is accepted.

Full analysis: `docs/design/node-model-architecture.md` §2 D5, D6, D10.

## History

- 2026-07-03: decided (owner). Parent-declared composition drives validation, foldering and AI intent.
- 2026-07-03: review pass, user-ratified, folded into Decision above: (1) one mechanism only, the child-side `cardinality_per_instance_per_parent` field is subsumed by parent-declared composition; (2) the legibility law covers structure and text, not tool-native navigation.
