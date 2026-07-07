## Why

a2kay's field validation is flat-only: `field_schema` maps `string`/`int`/`bool`/`datetime`/`list[string]`, and `FieldSpec` has no notion of sub-fields. But structured knowledge we must ingest is nested — the `statement` primitive (per the `structured-knowledge-ingestion` exploration, D9) needs `statements: list[object]` with validated sub-fields (`content`, `link`, `evidence`), and the only way to *guarantee* that structure is to validate it. This change is the prerequisite step 1 of that sequence: teach the field engine to validate nested objects. It is also wanted independently — a2kay will carry nested data beyond statements.

## What Changes

- **Two new type tokens:** `object` and `list[object]`, added to the field-schema type map and the allowed-token set.
- **`FieldSpec` gains an optional recursive `fields`** — a tuple of child `FieldSpec`s declaring an object's sub-fields (absent for the flat types).
- **`field_schema()` compiles recursively:** `object` → a JSON Schema object with `properties` + `required` from its sub-fields; `list[object]` → an array whose `items` is that object schema. Required sub-fields are enforced; a mistyped sub-value surfaces as a `type_coerce` finding — same machinery (`jsonschema` `Draft202012Validator`), just recursive.
- **`additionalProperties` stays permissive on nested objects** — consistent with the flat top-level behavior: declared sub-fields are typed, extra keys pass. Guarantees the *declared* shape without freezing the whole object.
- **The ontology YAML loader + meta-schema accept the new tokens and a nested `fields:` key**, so a kind can declare an `object`/`list[object]` field with sub-fields and it round-trips through `describe`.

## Capabilities

### New Capabilities
<!-- none — extends existing field/meta-schema behavior -->

### Modified Capabilities
- `validation-service`: `field_schema` compilation extends to `object`/`list[object]` with recursive sub-field validation; the meta-schema accepts the new tokens and nested `fields`.
- `ontology-engine`: `FieldSpec` may declare nested `fields`; they round-trip through the ontology store (YAML load/dump) and `describe`.

## Impact

- **Code:** `core/field_schema.py` (`_TYPE_MAP`/`ALLOWED_TYPE_TOKENS`, recursive `field_schema`/`_property_schema`); `core/schema.py` (`FieldSpec.fields`); `services/ontology_store.py` (`_field_from_yaml` recursion); `core/meta_schema.py` (nested `fields` + tokens).
- **Backward compatibility:** flat fields are entirely unchanged (a `FieldSpec` with no `fields` compiles exactly as before); all existing kinds and the meta-schema conformance fixture keep passing.
- **Out of scope:** the `statement` primitive/kind itself, graph reification of statements into nodes/edges, and the basis/evidence epistemics — later steps in the `structured-knowledge-ingestion` sequence.
