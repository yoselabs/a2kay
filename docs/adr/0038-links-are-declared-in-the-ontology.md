# ADR 0038 — Links are declared in the ontology; the engine names no claim feature

**Date:** 2026-09-27
**Status:** Accepted (Alex, architecture grilling session, candidate 5 detour). Supersedes ADR 0037 §2's "`statement` stays built in as a derived node".
**Amended 2026-10-01 (a2kay-dhl.4):** the stopgap is closed. Evidence matching is the kernel-pack job `match-evidence`, its proposals are [asks](../glossary.md#ask), and `statement` is a kernel-pack inline kind — Decision 3 below no longer holds. The engine names no claim word.
**Y-statement:** In the context of a statement-and-evidence feature hard-coded across ~30 sites in 9 modules (`STATEMENTS_FIELD`, `STATEMENT_RELATIONS`, `supports_statements`, `default_strength`, `STRENGTH_TIERS`, a stored `basis`), while every other edge the graph holds comes either from the vault's shape (`contained_in`, `mention`) or from a declared relation, facing an ontology that cannot say "this field is a link", "each item of this list is a node" or "this field has a default" — so the engine had to say it instead — we decided that **the ontology declares links, inline item kinds and field defaults, and the engine only knows those three generic things**; that **`statement` is a core kind stored inline** in its owner's frontmatter; that **a link is always written `[[target]]`**; and that **`basis` is not stored and not computed by the engine** — a reader works it out from each evidence item's `strength` — accepting that the evidence-matching feature still names `statement`, `evidence` and `strength` until it moves to a job, because a claim is ontology, and an engine that knows one ontology's words cannot serve another's.

## Context

- A kind opted into claims with `supports_statements: true`, which injected a fixed `statements` field from code. The indexer reified each item into a `statement` node and emitted `has_statement`, `about`, `supported_by` and `attributed_to` edges under a table of fixed names.
- `default_strength` on a kind was a second way to write a field default, for one field.
- `basis` (the strongest `strength` among a claim's evidence, floor `asserted`) was computed after every index pass and stored as a node property.
- Every `allowed_relations` / `required_relations` entry in both packs is a folder child (project → decision). No pack declares a frontmatter link field.
- No entity in the owner's vault uses `statements`; the vault has no `.a2kay/ontology` copies. Removing the old keys needs no data migration.

## Decision

1. **Field types gain links, inline kinds, ordered enums; fields gain `default`.**
   - `link[<kind>]`, `link[any]`, `list[link[<kind>]]`, `list[link[any]]` — each value is an edge from the entity, named after the field.
   - `list[<inline kind>]` — each item becomes a node of that kind, owned by the entity; an edge named after the field runs owner → item; the item's own link fields become edges from the item.
   - `enum[a < b < c]` — an enum whose values are listed weakest to strongest. The engine validates membership only; the order is shown to agents.
   - `default: <value>` — the value the graph records when an entity leaves the field out.
2. **Inline kinds.** A kind with `storage: inline` has no `file_pattern` and is never created on its own. `key: <field>` names the field that titles each item and, when the item has no `id:`, gives it its identity (a hash of owner and key). The ontology expands a `list[<inline kind>]` field with the inline kind's fields when it loads, and never writes that expansion back.
3. **`statement` is a core kind** (ADR 0037 §1), `storage: inline`, `key: content`, with fields `id`, `content`, `link`, `evidence`, `attributed_to`. A kind that wants claims declares `- name: statements, type: list[statement]`.
4. **A link is written `[[target]]`.** A write whose link field holds a bare value is refused (`link_format`, block). A link that resolves to an entity of a kind the field does not accept is refused (`link_target`, block). A missing target is still allowed: forward references are how notes get written. The indexer reads a bare value it finds in an old file, so no file drops out of the graph.
5. **Edges are named after their field.** `has_statement` → `statements`, `about` → `link`, `supported_by` → `evidence`, `attributed_to` unchanged.
6. **`basis` is the reader's.** Neither stored nor computed by the engine. The kernel constitution states the rule: the strongest `strength` among a claim's evidence, `asserted` when none.
7. **The old keys are gone.** `supports_statements` and `default_strength` are meta-schema findings that name their replacement.

## Consequences

- Deleted: `STATEMENTS_FIELD`, `apply_conventions`, `STATEMENT_RELATIONS`, `core/basis.py`, `derive_statement_basis`, `_effective_strength`, `EntityType.supports_statements`, `EntityType.default_strength`.
- The graph migrates by forcing one full re-derivation, so renamed edges and the dropped `basis` property do not linger.
- Evidence verification decides "open" from edges: a claim with no bound `evidence` edge to an entity whose `strength` is above `asserted`. It keeps naming `statement`, `evidence` and `strength` until it moves to a pack job (a job cannot reach search or a proposals table today).
- `allowed_relations` / `required_relations` stay, meaning folder children.

## Rejected

- **Evidence on the entity (`supported_by:` beside the claims).** Loses which document backs which claim.
- **A file per claim.** A person with forty claims becomes forty files nobody edits by hand.
- **A claim written on the link itself** (`employer: [{target, evidence}]`). A second format for one thing; the owner chose one place for claims.
- **A `derived:` rule in YAML for `basis`.** A query language in YAML, and a stored value that goes stale.
- **Bare link values.** Invisible to Obsidian, and a typo waits silently instead of showing as a broken link.
