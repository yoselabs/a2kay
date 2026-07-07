## Context

`core/field_schema.py` compiles a `FieldSpec` list to a JSON Schema via a fixed flat `_TYPE_MAP` (`string`/`int`/`bool`/`datetime`/`list[string]`), validated by `jsonschema`'s `Draft202012Validator`. `FieldSpec` (`core/schema.py`) is a frozen dataclass of `name`/`type`/`required`/`enum`. The ontology loader (`ontology_store._field_from_yaml`) builds a `FieldSpec` per YAML field dict; the packaged meta-schema (`core/meta_schema.py`) validates a type definition's own structure, keying its allowed field types off `ALLOWED_TYPE_TOKENS`. All of this is flat — there is no way to declare or validate an object with sub-fields. The `statement` primitive needs exactly that.

## Goals / Non-Goals

**Goals:**
- Declare and validate nested objects (`object`, `list[object]`) with typed, optionally-required sub-fields.
- Reuse the existing `jsonschema` machinery — recursion, not a new validator.
- Zero behavior change for flat fields; the meta-schema fixture keeps passing.

**Non-Goals:**
- The `statement` kind, graph reification, basis/evidence (later steps).
- Arbitrary JSON Schema power (oneOf/patternProperties/etc.) — only nested records of the existing scalar/list tokens.
- Deep-nesting limits or `additionalProperties: false` strictness (kept permissive, consistent with today).

## Decisions

**D1. `FieldSpec` gains an optional recursive `fields: tuple[FieldSpec, ...] | None`.**
Absent (`None`) for the flat types — those `FieldSpec`s are byte-identical to today. Present only for `object`/`list[object]`, holding the child `FieldSpec`s. Recursion is the natural shape: a sub-field is just a `FieldSpec`, so no second type is introduced. *Alternative rejected:* a separate `ObjectFieldSpec` class — needless divergence; the compiler and loader would fork.

**D2. Two tokens, compiled recursively.**
`_property_schema` becomes recursive:
- `object` → `field_schema(field.fields)` — i.e. the exact same `{type: object, properties, required}` compiler, applied to the sub-fields.
- `list[object]` → `{type: array, items: field_schema(field.fields)}`.
`field_schema()` itself is unchanged in shape (it already emits `{type: object, properties, required}`); it just now recurses through `_property_schema`. Required sub-fields land in the nested object's own `required` array, so `jsonschema` enforces them at depth and reports the path — surfacing as a `type_coerce` finding naming the sub-field, exactly like a flat mistype.

**D3. `additionalProperties` stays permissive at every level.**
The flat compiler never sets `additionalProperties: false` (frontmatter carries `id`/`type`/`title` etc. the ontology doesn't model). Nested objects follow the same rule: declared sub-fields are typed and required-checked; undeclared sub-keys pass. This guarantees the *declared* shape (what we need for statements) without freezing the object — and keeps one consistent rule top-to-bottom.

**D4. The loader recurses; the meta-schema recurses.**
`_field_from_yaml` builds child `FieldSpec`s from a nested `fields:` list (mapping each child dict through itself). The meta-schema's `fields` item schema gains an optional `fields` array that references the field schema recursively (a `$ref` to a `$defs` field-definition), and its `type` enum already derives from `ALLOWED_TYPE_TOKENS`, so adding the two tokens to `_TYPE_MAP` extends the meta-schema automatically. Round-trip (load → dump → describe) preserves nested `fields` the same way `enum` is preserved.

**D5. `object`/`list[object]` in `_TYPE_MAP` are markers, not static fragments.**
The other tokens map to a fixed dict; these two can't (their schema depends on sub-fields). They are registered in `ALLOWED_TYPE_TOKENS` (so the meta-schema accepts them) but `_property_schema` special-cases them to recurse. A declared `object` field with **no** `fields` compiles to an open `{type: object}` (valid, just unconstrained) rather than erroring — lenient, matching the permissive posture.

## Risks / Trade-offs

- **[Unbounded nesting depth]** → recursion has no explicit cap; acceptable because ontology YAML is authored, not adversarial, and jsonschema handles arbitrary depth. If ever a concern, a depth guard is a one-line addition. Not adding one now (YAGNI).
- **[A `list[object]` field with no `fields`]** → compiles to `array of open objects` — valid but weak. Not an error, matching D5's leniency; authoring omission surfaces as "everything passes," not a crash.
- **[Meta-schema recursion via `$ref`]** → must define the field item under `$defs` and self-reference; standard JSON Schema, but the existing meta-schema is inline. Refactor the field-item into a named `$def` so both the top-level `fields` and nested `fields` reference it.
- **[`type_coerce` path depth]** → a deep mistype's finding names the sub-field (`err.path[0]`); the existing finding format uses the first path element. Verify the reason still points at the offending sub-field meaningfully (may include the parent field name for clarity).

## Migration Plan

Additive and backward-compatible — no data migration. Flat `FieldSpec`s and all existing kinds are unaffected; the meta-schema's 10-bootstrap fixture keeps passing. Land, `make check` green, merge. Unblocks step 2 (the `statement` primitive) in `structured-knowledge-ingestion`.

## Open Questions

- Should a deeply-mistyped sub-value's finding include the *parent* field name (`statements.content`) not just `content`? Leaning yes for clarity, but must not break existing flat `type_coerce` reason format — decide during implementation against the actual `err.path`.
