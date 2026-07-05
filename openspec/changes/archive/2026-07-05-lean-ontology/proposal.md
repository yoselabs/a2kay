# Lean ontology

## Why

A2K is a greenfield product that owes the legacy `~/Documents/Knowledge` corpus nothing — no import bridge, no back-compat. The just-shipped `a2kay-frontmatter-field-aliases` change was built for the opposite premise ("import the old KB cleanly"), which is now rejected: it loads compat machinery onto the server for a corpus we've disowned. It must go.

At the same time, a survey turned up a vein of the same character: schema surface carried for a premise that no longer holds, or declared with **no live consumer**. The governing rule we adopt here: **carry a field/verb only if something reads it now.** Everything speculative or compat-only is removed.

Finally, A2K aligns its label vocabulary with OKF (`title`) and gives every kind a required **`when_to_use` trigger** so `intro` can route the agent (L) to the right kind on the first try, instead of L discovering kinds by trial-and-error. `intro` prescribes *when* to reach for a kind; the per-kind field detail stays behind the CLI `describe`, and L recovers missing-field mistakes from the (already complete) validation errors.

This change is read/schema-side and additive-or-removing only; it ends up **simpler than before the aliases change**. (The `kind`→`type` OKF rename is a separate follow-up; this change stays in `kind` terms and deliberately shrinks the surface that rename will touch.)

## What Changes

- **Revert field aliases entirely.** Remove `FieldSpec.aliases`, the `field_value`/`field_present`/`label_field` resolver, the meta-schema `aliases` key, the bootstrap `aliases: [name]` lines, and the three read-side routing sites (indexer / `list_` summary / required-field check revert to reading `title` / canonical-key directly).
- **One label field: `title`, everywhere.** Rename `display_name` → `title` on `person` and `profile` (+ their templates) so every kind's human label is `title` (OKF-aligned, fully consistent). With that, the indexer's plain `frontmatter.get("title")` is correct for all kinds — no resolver needed.
- **Despeculate the schema.** Remove `KindSchema.ignore_as_extraction_target` (S3, no consumer); the FieldSpec form-metadata `widget_hint`/`description` and `KindSchema.display_priority` (S4, deferred-UI scaffolding, no v0.1 effect); the `convert` verb + `allowed_conversions` (S5, inert — no kind allows any conversion); and the explicit `on_create_emit` override path (S6 — derivation from composition covers every case).
- **Every kind declares a required `when_to_use` trigger.** A one-line string on `KindSchema`, enforced by the meta-schema (a kind without it fails register/load), authored on all 10 bootstrap kinds, and surfaced by `intro` as the kind menu ("reach for X when …").
- **Correct the MCP-surface invariant.** Drop the now-removed `convert` from the operator-verb list, and fix pre-existing stale drift: the spec claims `exists` is "retained CLI-only," but `exists` was removed in Change 6 (the test already asserts it does not exist).

## Capabilities

### New Capabilities
<!-- none: refines existing capabilities -->

### Modified Capabilities
- `ontology-engine`: removes read-side aliases and FieldSpec/KindSchema form-metadata; adds a required `when_to_use` trigger per kind, enforced by the meta-schema.
- `graph-index`: node title is read directly as `title` again (label-field alias resolution removed).
- `validation-service`: required-field presence is canonical-key existence again (alias resolution removed).
- `entity-crud`: `list_` summary title read directly as `title`; the `convert` verb (kind-change) is removed.
- `bootstrap-ontology`: `name` alias removed; `person`/`profile` use `title` not `display_name`; every shipped kind declares a `when_to_use` trigger.
- `mcp-surface`: operator-verb invariant drops the removed `convert` and the stale `exists`.
- `discovery-handshake`: `intro` surfaces the available kinds with their `when_to_use` triggers.

## Impact

- Affected code: `core/schema.py` (drop aliases + resolver + form-metadata + display_priority + ignore_as_extraction_target; add `when_to_use`), `core/meta_schema.py` (drop `aliases`; require `when_to_use`), `services/ontology_store.py` (round-trip changes), `services/graph_indexer.py` + `routers/entity.py` + `services/validation.py` (revert the three alias routing sites; remove `convert`), `routers/responses.py` + `routers/ontology.py` (drop form-metadata from `describe`, add `when_to_use`), `routers/meta.py` (intro kind menu), `bootstrap/ontology/*.yml` (drop `aliases`, `display_name`→`title`, add `when_to_use`), `bootstrap/templates/person.md`+`profile.md` (`display_name`→`title`). Delete the 6 alias test files + convert tests.
- Non-goals: the `kind`→`type` OKF rename (separate next change); any B2 projection work; re-adding form metadata (deferred until a real UI consumer exists).
