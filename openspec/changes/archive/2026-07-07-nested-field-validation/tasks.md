## 1. FieldSpec gains recursive sub-fields

- [x] 1.1 Add `fields: tuple[FieldSpec, ...] | None = None` to `FieldSpec` (`core/schema.py`); update the `type` docstring to list `object`/`list[object]`.
- [x] 1.2 In `ontology_store._field_from_yaml`, recursively build child `FieldSpec`s from a nested `fields:` list; on dump, round-trip nested `fields` (mirror how `enum` is handled).

## 2. Recursive compilation

- [x] 2.1 Add `object` + `list[object]` to `ALLOWED_TYPE_TOKENS` (`core/field_schema.py`).
- [x] 2.2 Make `_property_schema` recurse: `object` → `field_schema(field.fields)`; `list[object]` → `{type: array, items: field_schema(field.fields)}`; a missing/empty `fields` → open `{type: object}` (no error).
- [x] 2.3 Confirm required sub-fields enforce at depth and a deep mistype surfaces as a `type_coerce` finding; decide whether the reason includes the parent field name (per design Open Question) against the real `err.path`.

## 3. Meta-schema accepts nesting

- [x] 3.1 Refactor the meta-schema's field-item into a named `$defs` definition; add an optional recursive `fields` array referencing it; the `type` enum already derives from `ALLOWED_TYPE_TOKENS` (task 2.1 extends it).
- [x] 3.2 Confirm the 10 bootstrap types still pass the meta-schema (conformance fixture unchanged).

## 4. Tests

- [x] 4.1 `field_schema`: `object` with required sub-field, `list[object]` per-element validation, well-formed nested value clean, undeclared sub-key passes, empty-`fields` object is open.
- [x] 4.2 `validate_entity`: missing required sub-field and mistyped sub-value each emit a `type_coerce` finding; a valid `statements`-shaped value is clean.
- [x] 4.3 Ontology store: nested `fields` round-trip through load/dump/describe; flat field has no `fields`.
- [x] 4.4 Meta-schema: a kind declaring nested `fields` passes; the 10 bootstrap types still pass; flat behavior unchanged.

## 5. Gate

- [x] 5.1 `make check` green (ruff + ty + a2lint + pytest, whole codebase, no carve-outs).
