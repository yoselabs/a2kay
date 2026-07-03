## Context

`ValidationService.validate_entity` (`services/validation.py`) today runs exactly two checks: `_check_required_fields` (presence only) and `_check_required_relations`. The `CheckName` literal and `DEFAULT_SEVERITY` include `type_coerce`, but **nothing emits it** — there is no type validation. `FieldSpec.type` is a free string (`"string" | "int" | "list[string]" | "bool" | "datetime"`) that is stored, round-tripped, and shown by `describe`, but never enforced.

The node-model design (D8) resolves this by splitting validation: **field values → JSON Schema** (a standard, well-tooled library), **ontology structure → a2kay's own rules** (composition/cardinality/`file_pattern`, delivered in Change 1). This change implements the field half and defines the meta-schema. §7 item 7 fixes the authoring shape (compile, don't hand-author raw schema); §7 item 9 fixes the meta-schema's home (the package).

Deliberately narrow: this changes *what* field validation checks, not *when* it fires. The save-time/sync-gate/ratchet posture is Change 4. Here, findings continue to flow through the existing severity model exactly as `required_field` does today (warn by default, `validation_overrides` can escalate).

Constraints carried in: whole-tree `make check` (AGENTS.md §1); tests-first; verbs `async def` via `asyncio.run`; `jsonschema` is the one budgeted new dependency.

## Goals / Non-Goals

**Goals:**
- Compile each kind's `FieldSpec` list to a JSON Schema and validate frontmatter against it via `jsonschema` (types, enums, arrays, `date-time` format).
- Make `type_coerce` an actual emitter routed through the existing severity model.
- Define a meta-schema (JSON Schema) that validates a kind definition's own `fields` structure; ship it in the package.
- Add optional `enum` to `FieldSpec` (compiles to JSON Schema `enum`), round-tripped through the ontology store.
- Keep `FieldSpec` as the hand-authored shape; the compile is internal.

**Non-Goals:**
- Changing gate posture (save-time vs sync-gate vs ratchet) — Change 4.
- Whole-schema-as-JSON-Schema — JSON Schema covers *fields* + the meta-schema only; composition/cardinality/`file_pattern` stay custom (they can't be expressed in JSON Schema).
- Hand-authored raw JSON Schema in kind YAML — authors keep writing `FieldSpec`.
- Body-structure validation (required headings) — backlog.
- Format validation beyond `date-time` (no email/uri/etc. in v1 unless a field needs it).

## Decisions

### D-1: `FieldSpec` compiles to JSON Schema; authoring shape unchanged (§7 item 7)
A pure function `field_schema(fields: tuple[FieldSpec, ...]) -> dict` produces `{"type": "object", "properties": {...}, "required": [...]}`. `FieldSpec` stays the YAML shape, so `widget_hint`/`display_priority`/`description` (ADR 0022) are untouched and there is no migration of the 10 bootstrap kinds' authoring. Rationale: JSON Schema *does* tolerate annotations (`$comment` + unknown keywords are legal), so a raw-block approach was viable — but compiling from the typed shape wins on churn (no YAML rewrite) and readability (authors keep the terse `FieldSpec`).
- *Alternative rejected:* store raw JSON Schema in the `fields` block. Forces every kind's YAML to change, mixes form-metadata into schema via `x-kay-*` extensions, and makes hand-authoring verbose for no v1 gain.

### D-2: Type-token → JSON Schema mapping is a fixed table
`string`→`{type:string}`; `int`→`{type:integer}`; `bool`→`{type:boolean}`; `datetime`→`{type:string, format:date-time}`; `list[string]`→`{type:array, items:{type:string}}`. `required=True` adds the field to the object's `required` array. An unknown token is a **meta-schema** violation (the kind definition is malformed), not a silent pass. `date-time` uses `jsonschema`'s format checker (opt-in via `format_checker`), so datetime fields actually validate.
- *Alternative rejected:* infer types loosely / coerce. That is the documented silent-failure graveyard (Dataview) the ontology exists to avoid.

### D-3: The meta-schema is a packaged JSON Schema (§7 item 9)
A JSON Schema file shipped in the package validates a kind definition's structure: `fields` is a list of objects with a `name` and a `type` drawn from the allowed token set, optional `enum` is a non-empty array, cardinality tokens (where present) match the vocabulary. It validates vault-resident kind YAML **on load** (`ontology_store`) and on `ontology.register/update`. It lives in the package because it is a2kay's invariant, not vault content; a vault cannot weaken it.
- *Alternative rejected:* meta-schema in the vault `.a2kay/`. A vault could then corrupt or soften its own invariants; the meta-schema is the fixed bootstrap axiom (design D9).

### D-4: Field validation reuses the existing severity model, not a new gate
Type violations emit `type_coerce` findings through `_severity_for` → `validation_overrides`/`DEFAULT_SEVERITY` (warn by default). `validate_entity` keeps its signature and result shape; callers (create/update) are unchanged. This keeps the change to "what is checked," leaving "when/how hard" to Change 4.
- *Alternative rejected:* introduce blocking now. Would entangle with the gate-posture change and risk trapping edits on legacy data before the ratchet (Change 4) exists.

### D-5: `jsonschema` is invoked with a compiled validator + format checker
Compile once per kind (cache the validator on schema register, invalidate on update) rather than per-entity, and pass a `FormatChecker` so `date-time` is enforced. Errors from `jsonschema` are mapped to `type_coerce` findings with a reason naming the field + the failed constraint.
- *Alternative rejected:* validate with the module-level `jsonschema.validate` per call. Recompiles the schema every time; the validator-per-kind cache is cheap and idiomatic.

## Risks / Trade-offs

- **Introducing type checks could turn existing real-vault data into a wall of warnings.** → Findings are warnings under the unchanged severity model (not blocking), and bootstrap kinds use only `string`/`datetime`/`list[string]`; the `datetime` fields in real data are ISO-8601 already. A real-vault read-only `validate_vault` run quantifies the warning count before merge; if a legitimate value trips a format check, relax that field's format rather than the data.
- **`date-time` format strictness may reject values the KB considers valid** (e.g. a bare date `2026-07-04`). → Audit the actual `datetime` field values in the real vault; if bare dates are used, map `datetime` to `format:date` or accept both, decided from data not assumption (open question below).
- **Meta-schema could reject a currently-loadable bootstrap kind.** → The meta-schema is authored to accept exactly the 10 existing kinds first (they are the conformance fixture); only then is it tightened. A bootstrap kind failing its own meta-schema is a build-breaking test.
- **`jsonschema` version drift.** → Pin a compatible major; it is a mature, stable library. No transitive weight concern (pure Python).

## Migration Plan

1. Add `jsonschema`; land the compiler + meta-schema behind tests (tests-first), with the 10 bootstrap kinds as the meta-schema conformance fixture.
2. Wire type validation into `validate_entity` via the compiled validator; confirm `required_field` behavior is preserved (presence) and `type_coerce` now fires on type mismatch.
3. Real-vault read-only `validate_vault`: record the type-violation warning count; investigate any surprising `datetime`/`list` findings (feeds the date-time open question).
4. `make check` green whole-tree.
- **Rollback:** revert the compiler wiring + dep; `validate_entity` returns to presence-only. Self-contained to the validation/schema layer; no id/path/entity changes.

## Open Questions

- Does the real KB use bare dates (`2026-07-04`) in `datetime` fields, or full timestamps? Determines whether `datetime` maps to `format:date-time`, `format:date`, or an either/or. Resolved by inspecting real-vault values during task work (read-only), not by guessing.
- Should `enum` ship in v1 or wait until a kind needs it? Leaning ship-the-mechanism (cheap, it is just a JSON Schema passthrough) even if no bootstrap kind uses it yet, so Change 4/later kinds have it.
