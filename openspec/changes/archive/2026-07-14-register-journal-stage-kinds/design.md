## Context

Kinds in a2kay are declarative YAML under `src/a2kay/bootstrap/packs/{kernel,k}/ontology/*.yml`
(`name`, `file_pattern`, `shape: leaf|container`, `fields`, `required_relations`,
`allowed_relations`, `supports_statements`). Containment is not stored explicitly —
the indexer derives a `contained_in` edge from the child file's `parent_path` capture
(`graph_indexer.py:351`), and `graph_store.contains(parent_uri)` reads it back **one
level** (`WHERE edge_type='contained_in' AND target_uri=?`). The `file_pattern` engine
(`core/file_pattern.py`) accepts only `{name}` and `{name:width}` placeholders — no
date derivation, no computed segments.

This change adds three kinds and makes the containment query transitive. The decisions
it implements are already settled in `a2kay-vault/ontology-decisions.md` (D1–D6); this
document is only the *how*.

## Goals / Non-Goals

**Goals:** add `register`+`register_item`, `journal`, `stage` kinds; make `graph_query(parent=…)`
roll up transitively so nested containers (stage → register → item) are reachable from
the top container.

**Non-Goals (other changes):** the generic edge-extraction refactor (Change 2); timeline
seeding, `Archive/` skip, frontmatter-search indexing, `k_source`/`migration_status`
conventions (Change 3); retrofitting `purchase_list` as a register instance; the actual
precious-content migration (a later data pass that *consumes* these kinds).

## Decisions

### D-A: register is a container kind; register_item is a leaf; vocab is convention, not engine-enforced
`register` (`shape: container`, `{parent_path}/registers/{slug}/README.md`) declares two
convention fields in its own frontmatter: `item_kind` (the domain word — `hypothesis`,
`problem`, `lead`) and `status_vocab` (a list). `register_item` (`shape: leaf`,
`{parent_path}/{n:04}-{slug}.md`, `supports_statements: true`) carries a mutable `status`
and an append-only body. Per D1, status vocabularies are **conventions, not enums** — the
engine does **not** validate an item's `status` against the register's `status_vocab`
(alternative rejected: enum-validation adds engine coupling and a schema change per new
domain, the exact sprawl D1's option B was rejected for). "All hypotheses" =
`graph_query(where={item_kind: hypothesis})` on registers → their children. This is why D2
(hypothesis) needs no separate kind.

*register_item stable ids:* the `{n:04}` sequence mirrors the existing `decision` kind
(never-reused per-container ordinals), reusing the same id-authority path rather than
inventing date/slug ids — stable ids + per-item status/evidence nodes are exactly what the
graph needs and what a single-file register would kill.

### D-B: journal is a leaf; idempotency falls out of id = date; path is flat (recommended)
`journal` (`shape: leaf`, id = `YYYY-MM-DD`, `supports_statements: true`), append-only body.
**Idempotency is free:** id = the date, and `entity_create` already hard-errors on an existing
id, so a second journal for the same date fails by construction — no new mechanism. Dates are
UTC (a vault-level timezone setting is a cheap later retrofit — files are renameable).

**Path — DECIDED (Alex, 2026-07-14): year/month folder hierarchy** —
`{parent_path}/journal/{yyyy}/{mm}/{slug}.md` (slug = the date `YYYY-MM-DD`), honoring D4.
Note this is *not* the existing calls/signals strategy, which is flat
(`{parent_path}/signals/{slug}.md`, date-in-slug) — journal is deliberately richer.
Mechanism is cheap and needs **no core `file_pattern` change**: `{yyyy}` and `{mm}` are
already valid placeholder *names* (`[a-zA-Z_]…`); the journal create path derives their
values from the date id and threads them as args, and `reverse_match` recaptures them from
the path (redundant-but-consistent with the date slug). One tasks item verifies
`reverse_match` handles the two extra nested literal/placeholder segments (same shape as the
existing `{parent_path}/decisions/{n:04}-{slug}.md` nesting).

### D-C: stage is a one-level container under project OR research
`stage` (`shape: container`, `{parent_path}/stages/{nn-slug}/README.md`), added to both
`project` and `research` `allowed_relations`. Its own `allowed_relations` cover the leaf and
container kinds it may hold (decision, signal, artifact, scoping_doc, register, journal) —
**deliberately excluding `stage`**, enforcing the one-level cap (no stage-in-stage). Because
the kernel's leaf patterns are `{parent_path}`-relative, a stage folder automatically gets its
own `decisions/`, `signals/`, `artifacts/` subtrees — the K `stages/NN-name/` habit this is
drawn from. Ordering is by slug prefix (`01-`, `02-`); **no `order`/`after` edges** — filenames
sort for free and `timeline` owns real temporal narrative (alternative rejected: an ordering
DAG nobody queries).

### D-D: containment queries become transitive (recursive)
`graph_store.contains` (and the `graph_query` `parent` filter) gain a transitive mode: a
recursive descent over `contained_in` so a top container reaches grandchildren. Needed because
a decision inside a stage is `contained_in` the *stage*, and a register_item is
project→stage→register→item (3 levels). Implement as a recursive CTE over the `contained_in`
edge in DuckDB. Default `graph_query(parent=…)` becomes transitive (the intuitive
"everything under X"); a one-level mode stays available for callers that need direct children only.

## Risks / Trade-offs

- **Two-homes filing tax** (a leaf can live in the project root *or* a stage) → Mitigations
  (all from D6/Round 5): a hard `when_to_use` rule "when in doubt, project root; a stage holds
  only what was born in that phase"; `entity.move` is id-preserving so re-homing rewrites zero
  links; transitive containment makes the union invisible to queries.
- **Transitive query cost** on a large graph → containment depth is shallow (≤3) and the
  recursive CTE is bounded by it; measure on the real vault, add a depth guard if needed.
- **Silent status typos** (no enum validation) → accepted per D1; a lint/report can flag
  out-of-vocab statuses later without coupling the engine to any domain.

## Migration Plan

Additive only — no existing entity changes shape. Ship kinds + templates + the transitive
query together; `make check` + a fresh `index_vault` must stay green. Rollback = revert the
YAMLs/template files and the query change; no data migration to unwind (no entities of these
kinds exist yet). The precious-content data migration is a separate later pass.

## Open Questions

1. ~~Journal path~~ — **RESOLVED (Alex):** year/month folders `journal/{yyyy}/{mm}/{slug}.md`.
2. **register folder name** — `registers/` vs. `register/`? (Recommend plural `registers/`,
   matching `decisions/`/`artifacts/`; taking this default unless Alex objects.)
3. Should the default `graph_query(parent=…)` be transitive (recommended) or opt-in via a flag,
   to avoid surprising existing one-level callers? (Audit current callers in tasks; recommend
   transitive-default with a one-level opt-out.)
