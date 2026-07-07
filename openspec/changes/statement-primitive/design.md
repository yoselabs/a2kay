## Context

`structured-knowledge-ingestion` D3 fixes the statement shape (`content`/`link`/`evidence`, `basis` derived) and D7 stores it as a nested field reified into the graph later. Step 1 (`nested-field-validation`) shipped `object`/`list[object]` with recursive validation. This step defines the field and lets kinds opt in. The user chose "define once in code, inject via a flag" over declaring the nested block in each yml — because the shape spans 7 files (company k-only; person/project/research in both kernel and k) and will grow in step 4, so a single source of truth prevents drift. `EntityType` is a frozen dataclass built by `ontology_store._from_yaml`; `_to_yaml` serializes it back.

## Goals / Non-Goals

**Goals:**
- One canonical `statements` definition; kinds opt in with a boolean, never a copied block.
- Validate via the existing nested engine; no new validation code.
- Clean round-trip: flag in, flag out — injected field never materializes into yml.

**Non-Goals:**
- Graph reification, basis derivation, evidence semantics (steps 3–4). `evidence` is just an optional list of link strings here.
- A general "field mixin/convention" framework — one named convention (`statements`) now; generalize only if a second convention wants it (rule of three).
- Migrating real K claims (later).

## Decisions

**D1. The canonical field lives in code, once.**
Define `STATEMENTS_FIELD: FieldSpec` (name `statements`, `list[object]`, sub-fields `content: string required`, `link: string`, `evidence: list[string]`) in `core/schema.py` alongside `FieldSpec`. This is the single source of truth; step 4 edits it here and every opted-in kind gets the change for free.

**D2. Opt-in via `EntityType.supports_statements: bool = False`.**
A kind declares `supports_statements: true` in its yml. Default `False` keeps every existing kind byte-identical.

**D3. Injection at materialization; the field is not stored in yml.**
`_from_yaml` appends `STATEMENTS_FIELD` to the kind's `fields` when `supports_statements` is set (and the kind doesn't already declare a `statements` field). `_to_yaml` writes `supports_statements: true` and **omits** any injected `statements` field from the serialized `fields`. Result: on disk the yml carries only the flag; in memory the kind has a real, validatable `statements` field. Register (API) path routes through the same normalization so a programmatically-registered kind behaves identically. *Why inject into `.fields` rather than a separate `.all_fields()`?* Every consumer (validation's `field_schema`, `describe`, meta-schema round-trip) already reads `.fields`; injecting there means zero downstream changes. The only place that must special-case it is the serializer (strip on dump) — one localized rule.

**D4. `statements` is a reserved field name when the flag is set.**
If a kind both sets `supports_statements` and authors its own `statements` field, the authored one wins (no double-inject) and dump preserves it. This edge is unlikely but defined, not undefined.

**D5. Meta-schema accepts `supports_statements`.**
Add `supports_statements: {type: boolean}` to the meta-schema so the flag is a recognized, typed key (other keys already pass through, but making it explicit documents it and rejects a non-boolean).

**D6. Scope to the four subject kinds.**
`company`/`person`/`project`/`research` carry the flag — entities you accumulate findings about. `note`/`adr`/`timeline`/`artifact` do not. For person/project/research the flag goes in **both** kernel and k ymls (k overrides are whole-file), so kernel-only vaults and k vaults both get it; company is k-only.

## Risks / Trade-offs

- **[Injected field invisible in yml]** → statements won't appear when reading a kind's yml, only the flag. Mitigate: `describe` shows the effective field (it reads `.fields`, post-injection), so the runtime view is complete; the flag is self-documenting.
- **[Dump must strip the injected field]** → if the strip is missed, round-trip materializes the nested block into yml (defeating DRY). Covered by an explicit round-trip test: load a flagged kind, dump it, assert the yml has the flag and no `statements` block.
- **[Frozen EntityType + injection]** → injection builds a new `EntityType` with the extended `fields` tuple (frozen-safe); no mutation.
- **[Two injection sites (load + register) drift]** → centralize in one `_with_statement_convention(et)` helper called by both, not copy-pasted.

## Migration Plan

Additive, no data migration. Land, `make check` green, merge. The four subject kinds gain an optional `statements` field; nothing else changes. Unblocks step 3 (reify statements as graph nodes/edges).

## Open Questions

- None blocking. Whether to generalize the inject mechanism to other conventions (aliases/legal_name could have used it) is deferred until a second convention wants it.
