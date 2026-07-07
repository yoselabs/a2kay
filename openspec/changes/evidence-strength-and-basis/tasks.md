# Tasks — evidence-strength + derived basis

Tests-first (AGENTS.md §2): each requirement's scenario is a failing test before code.

## 1. The ranked scale (`core/basis.py`)

- [x] 1.1 Write `tests/core/test_basis.py`: `STRENGTH_TIERS` order; `basis_from_strengths`
      returns `asserted` on empty/all-NULL, the max tier otherwise, ignores unknown tokens.
- [x] 1.2 Add `src/a2kay/core/basis.py`: `STRENGTH_TIERS = ("asserted", "corroborated",
      "documented")`, `KNOWN_STRENGTHS` (the authorable subset), `basis_from_strengths(iterable)`.

## 2. Kind `default_strength` + `strength` field (ontology)

- [ ] 2.1 Write `tests/core/test_schema.py` / ontology tests: `EntityType.default_strength`
      round-trips through the codec; meta-schema accepts `corroborated`/`documented` and
      rejects an out-of-tier value; `artifact` declares `default_strength: documented` and a
      `strength` field.
- [ ] 2.2 `core/schema.py`: add `default_strength: str | None = None` to `EntityType`.
- [ ] 2.3 `core/meta_schema.py`: add optional `default_strength` enum
      (`corroborated`/`documented`) to the type meta-schema.
- [ ] 2.4 `services/ontology_store.py`: parse `default_strength` in the codec (`raw.get`).
- [ ] 2.5 `bootstrap/packs/kernel/ontology/artifact.yml`: add `default_strength: documented`
      and an optional `strength` (`string`) field.

## 3. Schema v9 node columns (`services/graph_store.py`)

- [ ] 3.1 Write `tests/services/test_graph_store.py`: `SCHEMA_VERSION == 9`; v8→v9 migration
      adds nullable `strength` + `basis`; Node round-trips both; a set-basis/set-strength
      accessor persists and reads back.
- [ ] 3.2 Bump `SCHEMA_VERSION` to 9; add `strength TEXT` + `basis TEXT` to the node table;
      guarded `ALTER TABLE ... ADD COLUMN` for each (after the v8 renames, mirroring
      `derived_from`); extend the Node dataclass, upsert, all SELECT column lists, and
      `_row_to_node`.
- [ ] 3.3 Add accessors: set/read strength and basis by node URI (whatever the indexer needs
      to write derived values in pass 2 without a full Node rebuild).

## 4. Derive strength + basis (`services/graph_indexer.py`)

- [ ] 4.1 Write `tests/services/test_graph_indexer.py` cases for every graph-index delta
      scenario: kind-default strength, authored override, NULL strength; documented basis,
      strongest-wins, asserted floor (no/pending evidence), upgrade-on-reindex. Use anonymized
      fixtures only (Acme/Robin Vale/artifact scan).
- [ ] 4.2 Pass 1: resolve each node's `strength` (authored `strength` field ∈ known tiers,
      else kind `default_strength`, else None) and store it on the node.
- [ ] 4.3 Pass 2: in `_index_statement_edges` (or right after), collect the `strength` of each
      resolved `supported_by` target and write `basis = basis_from_strengths(...)` onto the
      statement node.

## 5. Scrub + gate

- [ ] 5.1 Scrub the residual real datum in `openspec/specs/ontology-packs/spec.md`
      (`Soylent Bio International` → a fictional legal name) — constitution §2, caught in this
      change.
- [ ] 5.2 `openspec validate evidence-strength-and-basis --strict` passes.
- [ ] 5.3 `make check` green across the whole codebase (no carve-outs).
