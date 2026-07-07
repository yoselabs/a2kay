## Why

Step 2 of the `structured-knowledge-ingestion` sequence: give a2kay the `statement` primitive — a lean, validated way to state a sourced finding on an entity and interconnect it to another. Step 1 (`nested-field-validation`) made the nested shape validatable; this step defines the canonical `statements` field once and lets subject kinds opt in. It is the authoring/storage half only — reifying statements into graph nodes/edges (step 3) and the basis/evidence epistemics (step 4) come later. Without it, structured findings (K's `claims`) have nowhere compliant to land.

## What Changes

- **A canonical `statements` field, defined once in code.** Shape (design D3): `type: list[object]` with sub-fields `content` (string, **required**), `link` (string, optional — a wikilink to the interconnected object entity), `evidence` (`list[string]`, optional — wikilinks to supporting sources). No `confidence`/`since`/`verify_by`/`basis` — `basis` is derived (never authored) and the epistemics are step 4.
- **Kinds opt in with a one-line flag.** `EntityType` gains `supports_statements: bool`. A kind that declares `supports_statements: true` gets the canonical field **injected** at load/register time. The nested schema is never duplicated in yml — it lives in exactly one place, so it can evolve (step 4) without 7 copies drifting.
- **Round-trip is asymmetric by design:** the flag persists to yml; the injected `statements` field is **not** re-serialized (dump writes the flag, not the nested block).
- **Four subject kinds opt in:** `company`, `person`, `project`, `research` declare `supports_statements: true` in the packs. Structural/ephemeral kinds (`note`/`adr`/`timeline`/`artifact`) do not — statements are for entities you accumulate knowledge about.
- Validation flows through the step-1 nested engine unchanged: a missing required `content` surfaces as a `type_coerce` finding; a well-formed `statements` list is clean; an entity with no statements is clean (the field is optional).

## Capabilities

### New Capabilities
<!-- none — extends existing ontology behavior -->

### Modified Capabilities
- `ontology-engine`: `EntityType` gains a `supports_statements` flag; the canonical `statements` field is injected into opted-in kinds at load/register and round-trips (flag persists; injected field not re-dumped); the meta-schema accepts the flag.
- `ontology-packs`: `company`/`person`/`project`/`research` declare `supports_statements: true`.

## Impact

- **Code:** `core/schema.py` (`EntityType.supports_statements`; the canonical `STATEMENTS_FIELD`); `services/ontology_store.py` (`_from_yaml` injection, `_to_yaml` flag + strip); `core/meta_schema.py` (accept `supports_statements`); pack ymls for the 4 subject kinds (kernel + k overrides).
- **Backward compatibility:** additive and optional. Kinds without the flag are unchanged; the injected field is optional so no existing entity newly warns.
- **Out of scope:** graph reification of statements into nodes/edges (step 3); basis-from-evidence + reactive verification (steps 4–5); the ingestion constitution (step 6); migrating acme/contoso-capital's K `claims` into statements (waits for steps 3–4 — this step only establishes the field).
