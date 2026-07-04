# Design — Frontmatter field aliases

## Context

The eval proved the failure concretely: import a `~/Documents/Kay` slice, and every node lands with `title = null` plus a `missing:title` required-field finding, because the corpus labels entities with `name:`. The fix must be read-only (never mutate the corpus), declared on the ontology (not hardcoded in the reader), and land at exactly the sites that produce or check a label. Everything below follows from those three constraints.

## Decisions

### D-1: Aliases live on `FieldSpec`, mirroring `enum`

`FieldSpec` already carries an optional, YAML-round-tripped, tuple-typed constraint: `enum`. `aliases: tuple[str, ...] = ()` is the same shape and rides the same round-trip path (`_field_to_yaml` emits it when non-empty; `_field_from_yaml` coerces the loaded list to a tuple). No new persistence machinery, no new file, no meta-schema change beyond accepting the key. Aliases are declared **per field**, not per kind, because the alias vocabulary is a property of the field's meaning (`title` accepts `name`), not of the kind.

### D-2: Read-side only — the write path stays canonical

Aliases resolve when **reading** frontmatter (index, summary, validate). `create`/`update` continue to write the canonical key (`title:` / `display_name:`). Rationale: a single canonical on-disk vocabulary keeps the corpus self-consistent going forward; aliases are a compatibility bridge for what already exists, not a second write dialect. This also means the aliased value is **not** type-checked on import (`_check_field_types` validates the canonical key via JSON Schema; the canonical write path is where types are enforced). Import is deliberately lenient — the alternative (blocking import on a legacy value's type) defeats the purpose.

### D-3: Three primitives in `core/schema.py`, one home

Both read-title sites need the *value*; the required check needs *presence* with today's exact semantics. Rather than overload one function, `core/schema.py` (the home of `FieldSpec`) gains three small pure functions:

```
field_value(frontmatter, fieldspec)   -> value at canonical key, else first present alias, else None
field_present(frontmatter, fieldspec) -> True iff canonical key OR any alias key is in frontmatter
label_field(schema)                   -> the kind's label FieldSpec: `title` if declared, else `display_name`, else None
```

`field_present` is deliberately **not** `field_value(...) is not None`: today a required field explicitly set to `null` (`title: null`) satisfies the required check by key existence, and `field_value` would report that as missing. Presence must stay key-existence-based to avoid a silent behavior change on canonical-null fields. `label_field` is what lets the read-title sites work across kinds without hardcoding `"title"` — it returns the `display_name` field for `person`/`profile`.

### D-4: Three routing sites, no more

The label is produced or checked in exactly three places, each already holding the kind's `KindSchema`:

| Site | Today | After |
|------|-------|-------|
| `graph_indexer.py` index title | `fm.get("title")` | `lf = label_field(schema); field_value(fm, lf) if lf else fm.get("title")` |
| `entity.py` `list_` summary title | `fm.get("title")` | same resolution as above |
| `validation.py` `_check_required_fields` | `f.name not in frontmatter` | `f.required and not field_present(fm, f)` |

The `entity.py:list_` site was **not** in the original scoping note but is the same read-side `title=null` symptom on the summary surface, and it already has the schema in hand — including it makes the fix complete across every label-producing read path. The `read` verb itself returns raw frontmatter (no resolved title field), so it needs no change.

### D-5: `label_field` corrects the "all ten carry a title" assumption

The scoping note said to alias the `title` FieldSpec on all ten kinds. Two of them (`person`, `profile`) have no `title` field — they carry `display_name`. So the alias goes on each kind's **label field**: `title` for the eight title-kinds, `display_name` for `person`/`profile`. `label_field(schema)` encodes that same title-else-display_name precedence in the reader, so declaration and resolution agree. No kind declares a field literally named `name`, so `name` is unambiguously the foreign/legacy key — no collision risk.

## Risks / trade-offs

- **Ambiguity if multiple aliases are present.** `field_value` takes the first present alias in declared order; `field_present` is any-present. For v0.1 the only alias is `name`, so ordering is moot; the contract (declared order wins) is specified so future multi-alias kinds are deterministic.
- **Leniency on import type.** Accepted per D-2; the canonical write path remains the type-enforcement point.
- **Scope creep into a general field-mapping layer.** Explicitly resisted: v0.1 aliases only the label field on the bootstrap kinds. The R147 OKF adapter is where broader `kind`↔`type` mapping lands, reusing this primitive.

## Migration

None required. The change is additive and read-only: existing vaults gain correct titles and lose spurious `missing:title` findings on next index/validate; vaults already using canonical `title:` are unaffected (`field_present`/`field_value` hit the canonical key first).
