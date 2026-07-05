# Design — Lean ontology

## Context

Two forces converge here. First, the `a2kay-frontmatter-field-aliases` change (shipped hours ago) was built to import the legacy K corpus cleanly — a premise now explicitly rejected: **A2K is a greenfield product, not an iteration of the old KB, and owes it no compatibility.** Second, a survey of the schema surface found several fields/verbs carried for a dead premise or with no live consumer. The unifying rule: **A2K owns a lean, opinionated, OKF-aligned vocabulary — carry a field/verb only if something reads it now.**

## Decisions

### D-1: Revert field aliases in full

Aliases were read-side compat for a corpus we've disowned. Remove the whole apparatus — `FieldSpec.aliases`, `field_value`/`field_present`/`label_field`, the meta-schema `aliases` key, the bootstrap `aliases: [name]` lines, and the three routing sites. The routing sites revert to their pre-alias form: the indexer and `list_` read `frontmatter.get("title")`; `_check_required_fields` tests `f.name not in frontmatter`.

### D-2: One label field — `title`, on every kind

Rename `display_name` → `title` on `person` and `profile` (+ templates). OKF's recommended label is `title` (R147), and "one label everywhere" was the explicit goal (full consistency, no per-kind exception). Consequence that vindicates the revert: once every kind uses `title`, the indexer's plain `.get("title")` is correct for all kinds with **no resolver at all** — the aliases apparatus was solving a problem that this rename dissolves.

### D-3: Despeculate — remove what nothing reads

- **S3 `ignore_as_extraction_target`** (KindSchema): declared, round-tripped, read by nobody. Pure dead field.
- **S4 form-metadata** (`FieldSpec.widget_hint`/`description`, `KindSchema.display_priority`): ADR-0022 scaffolding for a deferred UI that doesn't exist; only flows to `describe`, no v0.1 effect. Removed now; trivially re-added when a UI consumer is real. `FieldSpec.enum` stays (it has a live validation consumer).
- **S5 `convert` verb + `allowed_conversions`**: no bootstrap kind allows any conversion, so `convert` can never succeed — inert surface. Removing it is clean: the shape *model* (`infer_shape`/`effective_shape`/the shape-consistency check) is independent and stays; only the convert-time container→leaf childless-downgrade guard goes, and it has no other caller. (The *binary* `conversion.convert()` used by `upload` is a different thing and stays until B2.)
- **S6 `on_create_emit` explicit override**: Change 1 derives auto-emit from required-card-1 composition; no kind uses the explicit form. Drop the override path, keep derivation (the "auto-creates companion" behavior is unchanged).

### D-4: Every kind declares a required `when_to_use` trigger

A one-line `when_to_use: str` on `KindSchema`, **enforced by the meta-schema** (a kind without it fails register/load — same discipline as a required field). It has no validation/storage effect on entities; its sole consumer is `intro`, which surfaces the kind menu ("reach for X when …"). This is the skill-trigger pattern applied to the ontology: `intro` prescribes *when* to pick a kind (routing), the CLI `describe` carries the *how* (fields), and L recovers a missing-field mistake from validation errors — which already report **all** missing required fields at once, so it's a single self-correcting round-trip, not a per-field tax. This is why no `describe` verb is added to the MCP surface.

Implementation note: `when_to_use` defaults to `""` on the dataclass (so programmatic construction doesn't break), but the meta-schema requires it non-empty, so every registered/loaded kind must declare it. All 10 bootstrap kinds get an authored trigger.

### D-5: Correct the MCP-surface invariant (and a stale-drift fix)

Removing `convert` drops it from the operator-verb scenario. While editing that requirement, fix pre-existing drift: the baseline says *"`exists` is retained CLI-only,"* but `exists` was removed in Change 6 — verified: no `exists` tool in any router, and `test_removed_verbs_do_not_exist` already asserts its absence. So `exists` is dropped from the requirement text and the operator scenario, like `next_id`. The eleven MCP tools are unchanged (`convert`/`exists` were never among them).

## Scope boundary

The `kind`→`type` OKF rename is a **separate follow-up change**. This change stays entirely in `kind` terms; by removing `convert`, the alias apparatus, and dead metadata first, it deliberately *shrinks* the surface that rename will sweep.

## Migration

None. Greenfield, no back-compat obligation. A vault authored with `display_name:` or `name:` is simply out of scope — A2K writes and reads `title:`.
