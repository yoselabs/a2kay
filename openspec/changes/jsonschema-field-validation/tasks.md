## 1. Dependency + field→JSON Schema compiler (tests-first)

- [ ] 1.1 Add `jsonschema` to `pyproject.toml` dependencies; `make check` still green (lockfile updated)
- [ ] 1.2 Write tests for a `field_schema(fields)` compiler: `string`/`int`/`bool`/`datetime`/`list[string]` → correct JSON Schema; `required=True` → in `required` array; `enum` → JSON Schema `enum`
- [ ] 1.3 Implement `field_schema()` (pure function; `services/validation.py` or a small `core/` helper) with the fixed type-token table + `date-time` format

## 2. Optional enum on FieldSpec

- [ ] 2.1 Write test that `FieldSpec(enum=[...])` round-trips through `ontology_store` YAML load/dump and `ontology.describe`
- [ ] 2.2 Add optional `enum: tuple[str, ...] | None` (or list) to `FieldSpec` (`core/schema.py`), defaulting absent
- [ ] 2.3 Round-trip `enum` in `ontology_store` `_field_to_yaml` + `_from_yaml` (list↔tuple coercion, omit when absent)

## 3. Meta-schema (packaged)

- [ ] 3.1 Write tests: a kind with an unknown `type` token fails the meta-schema; a non-array `enum` fails; all 10 bootstrap kinds pass
- [ ] 3.2 Author the meta-schema as a packaged JSON Schema asset (validates `fields` structure: `name` required, `type` in allowed set, optional non-empty `enum`, cardinality tokens where present); load it once
- [ ] 3.3 Confirm the 10 bootstrap kinds are the conformance fixture — meta-schema authored to accept them first, then tightened

## 4. Wire type validation into validate_entity

- [ ] 4.1 Write tests mapping the spec scenarios: wrong `datetime` value → `type_coerce` warn; scalar for `list[string]` → `type_coerce`; enum violation → `type_coerce`; fully-valid frontmatter → `ok`; required-field presence behavior preserved
- [ ] 4.2 Compile a per-kind validator (cache on `register`, invalidate on update) with a `FormatChecker`; run it in `validate_entity`, mapping `jsonschema` errors → `type_coerce` findings (field name + failed constraint) through `_severity_for`
- [ ] 4.3 Confirm `frontmatter_parse` stays always-block and `required_field` semantics unchanged

## 5. Meta-schema on register/load

- [ ] 5.1 Write tests: `ontology.register`/`update` with a malformed kind → malformed-schema error, no file written; `ontology_store.load` surfaces a malformed vault kind as a finding
- [ ] 5.2 Wire meta-schema validation into `ontology.register`/`update` (block) and `ontology_store.load` (finding), reusing the Change 1 schema-consistency pattern where sensible

## 6. Real-vault check + date-time open question

- [ ] 6.1 Inspect real-vault `datetime` field values (read-only): are they full timestamps or bare dates? Decide `datetime` → `format:date-time` vs `format:date` vs either, per the design open question; adjust the mapping table + a test to match
- [ ] 6.2 Run real-vault read-only `validate_vault`; record the `type_coerce` warning count; investigate any surprising findings (must be genuine data issues, not compiler bugs)

## 7. Gate

- [ ] 7.1 Update any validation-service / ontology-engine test fixtures affected by the new field validation
- [ ] 7.2 `make check` green across the whole codebase, no carve-outs (AGENTS.md §1); `openspec validate jsonschema-field-validation --strict` clean
