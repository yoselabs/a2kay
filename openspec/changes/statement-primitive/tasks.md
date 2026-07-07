## 1. Canonical field + flag

- [x] 1.1 Define `STATEMENTS_FIELD: FieldSpec` in `core/schema.py` (name `statements`, `list[object]`; sub-fields `content: string required`, `link: string`, `evidence: list[string]`).
- [x] 1.2 Add `supports_statements: bool = False` to `EntityType`.

## 2. Injection + round-trip

- [x] 2.1 Add `_with_statement_convention(et)` in `ontology_store` that returns `et` with `STATEMENTS_FIELD` appended when `et.supports_statements` and no `statements` field is already present; call it from both `_from_yaml` and the register/upsert path (single helper, no copy-paste).
- [x] 2.2 In `_from_yaml`, read `supports_statements` from the raw dict and apply the convention.
- [x] 2.3 In `_to_yaml`, write `supports_statements: true` when set, and omit any injected `statements` field from the serialized `fields`.
- [x] 2.4 Add `supports_statements: {type: boolean}` to the meta-schema.

## 3. Opt in the subject kinds

- [x] 3.1 Add `supports_statements: true` to `company` (k) and to `person`/`project`/`research` in **both** kernel and k packs. Leave `note`/`adr`/`timeline`/`artifact` untouched.

## 4. Tests

- [x] 4.1 Ontology: an opted-in kind exposes a `statements` `list[object]` field with required `content`; a non-opted kind has none.
- [x] 4.2 Validation: a well-formed `statements` value is clean; a missing required `content` emits `type_coerce`; an entity with no statements is clean.
- [x] 4.3 Round-trip: dump a flagged kind → yml has `supports_statements: true` and no nested `statements` block; reload → field re-injected.
- [x] 4.4 Meta-schema: `supports_statements: true` passes; a non-boolean is rejected.
- [x] 4.5 Packs: with the k pack, `company`/`person`/`project`/`research` carry statements; `note`/`adr`/`timeline`/`artifact` do not.

## 5. Gate

- [x] 5.1 `make check` green (ruff + ruff format + ty + a2lint + pytest, whole codebase).
