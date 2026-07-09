## Why

Surveying K's ~140 `Researches/` folders for the pending migration surfaced two recurring content shapes that don't fit any existing kind, plus a real gap in the shared `statements` primitive. `signals.md` files hold raw, atomic, append-only observations (channel sweeps, call notes, web finds) that get corroborated and synthesized into statements/decisions later — they are not statements themselves (too granular, too permanent, individually citable) and not `source` (not reused across parents). Some research/home-life folders (e.g. a Kazakhstan purchase list) hold structured line-item lists that want to be queryable and linked, not buried in prose. And neither `signal` nor ordinary `statements` can currently express *who/what said this* separately from *what backs this up* — `evidence` already covers corroboration, but attribution has no field.

## What Changes

- Add a `signal` kind (leaf, kernel): one raw observation per file, nested under whichever `research`/`project` was active when captured (`{parent_path}/signals/{slug}.md` — no numeric ordinal, avoiding the artificial ceiling `decision`'s `{n:04}` pattern has). `default_strength: asserted`, reusing the existing evidence/basis ladder unchanged — corroboration raises a signal's basis exactly like it does for statements, no new mechanism.
- Add a `purchase_list` kind (leaf, kernel): nested under `research`/`project` the same way. Line items are modeled as ordinary `statements` (not a bespoke `items:` schema) since the shape is expected to evolve.
- Add `origin` to the single canonical `STATEMENTS_FIELD` (`src/a2kay/core/schema.py`): an optional link to a person/company/call entity, distinct from `evidence`. Attribution ("who/what said this"), not corroboration ("does this check out"). Applies to every `supports_statements` kind automatically, plus the new `signal` kind's own top-level fields.
- Extend `research.yml`/`project.yml` (kernel + k-pack overrides) with `signal: 0..n` and `purchase_list: 0..n` allowed_relations.
- **Explicitly deferred**: a `hypothesis` kind. K's `hypotheses.md` content maps to ordinary `statement`s with hedged prose (per the existing ingestion-constitution rule that confidence is tone, never a field), evidenced by links to supporting `signal`s. Not part of this change.

## Capabilities

### New Capabilities
- `signal-kind`: the `signal` ontology kind — raw atomic observations, nested per-parent, evidence/basis reuse, no numeric ceiling.
- `purchase-list-kind`: the `purchase_list` ontology kind — nested per-parent, line items as statements.

### Modified Capabilities
- `bootstrap-ontology`: kernel pack gains two new kinds (`signal`, `purchase_list`); `research`/`project` gain new allowed relations.
- `ontology-engine`: the canonical `statements` field shape gains an `origin` sub-field alongside `content`/`link`/`evidence`.

## Impact

- `src/a2kay/core/schema.py` — `STATEMENTS_FIELD` gains an `origin` `FieldSpec`.
- `src/a2kay/bootstrap/packs/kernel/ontology/` — new `signal.yml`, `purchase_list.yml`; `research.yml`/`project.yml` gain relations.
- `src/a2kay/bootstrap/packs/k/ontology/` — corresponding k-pack overrides if any (check for existing `research.yml`/`project.yml` overrides, mirror the relation additions).
- `src/a2kay/bootstrap/packs/kernel/pack.yml`, `src/a2kay/bootstrap/packs/k/pack.yml` — kind lists.
- `src/a2kay/bootstrap/packs/kernel/templates/` — new `signal.md`, `purchase_list.md` templates (no dead placeholders — apply the same `{{ now }}`/`{{ parent }}`/`{{ n }}` lesson from the prior template-cleanup fix).
- No migration of actual K content — that remains separate, later work.
