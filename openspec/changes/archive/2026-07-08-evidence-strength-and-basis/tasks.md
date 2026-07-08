# Tasks — evidence-strength + derived basis

Tests-first (AGENTS.md §2): each requirement's scenario is a failing test before code.

## 1. The ranked scale (`core/basis.py`)

- [x] 1.1 Write `tests/core/test_basis.py`: `STRENGTH_TIERS` order; `basis_from_strengths`
      returns `asserted` on empty/all-NULL, the max tier otherwise, ignores unknown tokens.
- [x] 1.2 Add `src/a2kay/core/basis.py`: `STRENGTH_TIERS = ("asserted", "corroborated",
      "documented")`, `KNOWN_STRENGTHS` (the authorable subset), `basis_from_strengths(iterable)`.

## 2. Kind `default_strength` + `strength` field (ontology)

- [x] 2.1 Write `tests/core/test_schema.py` / ontology tests: `EntityType.default_strength`
      round-trips through the codec; meta-schema accepts `corroborated`/`documented` and
      rejects an out-of-tier value; `artifact` declares `default_strength: documented` and a
      `strength` field.
- [x] 2.2 `core/schema.py`: add `default_strength: str | None = None` to `EntityType`.
- [x] 2.3 `core/meta_schema.py`: add optional `default_strength` enum
      (`corroborated`/`documented`) to the type meta-schema.
- [x] 2.4 `services/ontology_store.py`: parse `default_strength` in the codec (`raw.get`).
- [x] 2.5 `bootstrap/packs/kernel/ontology/artifact.yml`: add `default_strength: documented`
      and an optional `strength` (`string`) field.

## 3. Canonicalize strength + derive basis (`services/graph_indexer.py`)

Built on `generic-node-properties` (`node_prop` + `set_prop`) — no graph schema change.

- [x] 3.1 Write `tests/services/test_graph_indexer.py` cases for every graph-index delta
      scenario: kind-default strength (queryable), authored override, no-strength; documented
      basis, strongest-wins, asserted floor (no/pending evidence), upgrade-on-reindex. Use
      anonymized fixtures only (Acme/Robin Vale/artifact scan).
- [x] 3.2 Pass 1: resolve each node's effective strength (authored `strength` ∈ known tiers,
      else kind `default_strength`, else none) and `set_prop(uri, "strength", tier)` when set —
      canonicalizing the kind default into a queryable prop.
- [x] 3.3 Pass 2: in `_index_statement_edges`, collect the `strength` prop of each resolved
      `supported_by` target and `set_prop(stmt_uri, "basis", basis_from_strengths(...))`
      (always, including the `asserted` floor).

## 4. Scrub + gate

- [x] 4.1 Scrub the residual real datum in `openspec/specs/ontology-packs/spec.md`
      (`Soylent Bio International` → a fictional legal name) — constitution §2, caught in this
      change.
- [x] 4.2 `openspec validate evidence-strength-and-basis --strict` passes.
- [x] 4.3 `make check` green across the whole codebase (no carve-outs).
