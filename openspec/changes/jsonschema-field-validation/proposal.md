## Why

a2kay's ontology promises that every node's frontmatter is schema-backed, but the field layer barely delivers: `validate_entity` only checks that required fields are *present* — there is **no type validation at all**. `type_coerce` is a declared severity key that nothing emits; a field declared `datetime` accepts `"banana"`, a `list[string]` accepts a scalar, and nothing notices. The node model leans on trustworthy field values (foldering, links, and the future UI all read them), so the field layer must actually validate types, enums, and nested shapes. Rather than hand-roll a type checker, a2kay adopts **JSON Schema** (the `jsonschema` library) — the robust, well-tooled standard for exactly this — for the field layer, while a2kay's own rules keep owning ontology *structure* (composition, cardinality, `file_pattern`). This also defines the **meta-schema**: the schema-for-schemas that validates a kind definition itself. Full rationale: `docs/design/node-model-architecture.md` §2 D8 and §7 items 7 + 9.

## What Changes

- **Field values are validated by JSON Schema.** Each kind's `FieldSpec` list **compiles to** a JSON Schema (object with typed properties + `required`), validated by the `jsonschema` library. This introduces type/enum/nested-object/format checking that does not exist today.
- **§7 item 7 — authoring shape stays `FieldSpec`, compiles to JSON Schema.** `FieldSpec` remains the hand-authored YAML shape (keeps `widget_hint`/`display_priority`/ADR 0022 form metadata untouched, minimal churn); the compile-to-JSON-Schema step is internal. Authors do not write raw JSON Schema by hand in v1.
- **Type vocabulary maps to JSON Schema:** `string`→`{type:string}`, `int`→`{type:integer}`, `bool`→`{type:boolean}`, `datetime`→`{type:string, format:date-time}`, `list[string]`→`{type:array, items:{type:string}}`. Optional per-field `enum` is supported (compiles to JSON Schema `enum`).
- **§7 item 9 — the meta-schema ships in the package.** A JSON Schema that validates a kind definition's own structure (a well-formed `fields` block, valid type tokens, valid cardinality vocabulary). It lives in the package (it validates vault-resident kind YAML on load), not in the vault. A malformed kind definition fails meta-schema validation.
- **Severity is unchanged.** Field-type violations flow through the existing `type_coerce` check name and the existing `DEFAULT_SEVERITY`/`validation_overrides` model (warn by default, escalatable per kind). `frontmatter_parse` stays the only always-block check. Gate *posture* (save-time vs sync-gate) is **not** touched here — that is Change 4 (`two-gate-validation`).
- **One new dependency:** `jsonschema`.

## Capabilities

### New Capabilities
<!-- none — extends existing validation -->

### Modified Capabilities
- `validation-service`: `validate_entity` gains real field-type validation by compiling each kind's `FieldSpec` list to a JSON Schema and validating frontmatter against it (types, enums, nested objects, formats); the `type_coerce` check becomes an actual emitter; the meta-schema validates kind definitions themselves.
- `ontology-engine`: a kind's `fields` are validated against the meta-schema at register/load; `FieldSpec` gains an optional `enum` for value constraints (form-metadata fields unchanged).

## Impact

- **Code:** `services/validation.py` (FieldSpec→JSON Schema compiler, route `_check_required_fields` + new type checks through `jsonschema`, meta-schema validation), `core/schema.py` (optional `enum` on `FieldSpec`; type-token→JSON-Schema mapping helper), a packaged `meta-schema` asset (e.g. `core/` or `bootstrap/`), `pyproject.toml` (`jsonschema` dep), `services/ontology_store.py` (round-trip `enum`).
- **Dependencies:** adds `jsonschema` (the single new dep the design budgeted).
- **Migration:** existing entities are not rewritten; new type violations surface as **warnings** (ratchet posture, per the unchanged severity model) — they do not block reads or, in v0.1, block writes unless a kind escalates `type_coerce`. Bootstrap kinds use only `string`/`datetime`/`list[string]`, all of which their current data already satisfies.
- **Surface:** no new MCP verbs; `validate_vault`/`validate_entity` outputs gain type-violation findings.
- **Breaking:** none for data; adding the `jsonschema` dep and compiling fields is internal. A kind YAML with an invalid type token now fails meta-schema validation (previously silently accepted) — **BREAKING** only for a malformed hand-authored kind, of which there are none today.
