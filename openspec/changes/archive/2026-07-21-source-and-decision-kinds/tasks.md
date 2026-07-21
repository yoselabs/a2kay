## 1. Rename `adr` → `decision`

- [x] 1.1 Write/update `tests/` assertions for the renamed type (bootstrap-ontology
      tests: type roster, decision-nesting scenarios, valid-parents-derived scenario)
      to expect `decision` instead of `adr` — tests-first, should fail red first.
- [x] 1.2 Rename `src/a2kay/bootstrap/packs/kernel/ontology/adr.yml` →
      `decision.yml`; update `name` and `when_to_use` to the domain-agnostic wording;
      keep `file_pattern`/`shape`/`fields` unchanged.
- [x] 1.3 Update `allowed_relations` entries from `adr` to `decision` in
      `src/a2kay/bootstrap/packs/kernel/ontology/project.yml`,
      `src/a2kay/bootstrap/packs/kernel/ontology/research.yml`, and their `k`-pack
      overrides.
- [x] 1.4 Grep-sweep the rest of the tree (`grep -rn '"adr"\|type="adr"\|adr\.md\|adr\.yml'`
      across `tests/`, `docs/`) and update any remaining references (test fixtures,
      docs prose) to `decision`.
- [x] 1.5 Run the bootstrap-ontology test suite; confirm green.

## 2. Add the `source` kind

- [x] 2.1 Write/update tests first (bootstrap-ontology + a new source-kind test
      module): creation lands at `Sources/{slug}/README.md`; missing `title` is
      rejected; `default_strength` resolves to `corroborated` on reindex; the
      evidence list-and-upgrade scenario (source-only → source+artifact → basis
      upgrades to `documented`) — should fail red first.
- [x] 2.2 Create `src/a2kay/bootstrap/packs/kernel/ontology/source.yml`: `leaf`
      shape, `file_pattern="Sources/{slug}/README.md"`, fields
      `id`/`title`(required)/`origin`/`date`/`url`/`note`/`aliases`,
      `default_strength: corroborated`, no `supports_statements`.
- [x] 2.3 Create `src/a2kay/bootstrap/packs/kernel/templates/source.md`.
- [x] 2.4 If the `k` pack conventionally id-prefixes top-level kinds (matching
      `company`/`person`), add a `k`-pack override for `source` with
      `file_pattern="Sources/{id}-{slug}/README.md"` and required `id` — confirm
      against how `company`/`person` k-pack overrides are structured before adding.
- [x] 2.5 Run the new tests; confirm green.

## 3. Whole-tree verification

- [x] 3.1 Real-vault read-only reindex — corrected target: `tests/test_real_vault.py`'s
      opt-in `KAY_VAULT` check runs against Robin's real K vault
      (`~/Documents/Knowledge`, per the test's own docstring), not `a2kay-vault`.
      Ran `KAY_VAULT=~/Documents/Knowledge uv run pytest tests/test_real_vault.py`:
      2 passed, including the assertion that `decision` nodes are found (path-pattern
      identification, not frontmatter-literal matching, so the renamed kind still
      resolves real on-disk `.../decisions/NNNN-*.md` files). `a2kay-vault` (the
      Companies/People migration target) was not touched — out of scope, read or write.
- [x] 3.2 `make check` green whole-tree (full suite, lint, type-check).
- [x] 3.3 Update `docs/design/k-migration-readiness.md`'s prose mentions of `adr` to
      `decision` (docs touch-up, not behavior).

## 4. Follow-ups (not blocking this change — file separately)

- [x] 4.1 Filed as a follow-up change: `source-vs-artifact-authoring-rule` (add a
      `source`-vs-`artifact` authoring rule to `.a2kay/constitution.md` in the vault;
      vault-local, human-gated content — out of this change's scope per design.md Risks).
- [x] 4.2 Filed as a follow-up change: `migrate-researches-projects` (the actual
      Researches/Projects/ migration, which consumes this ontology — separate, later,
      high-volume change).
