## 1. Schema: attributed_to on the canonical statements field

- [x] 1.1 Add `attributed_to` (`string`, optional) to `STATEMENTS_FIELD` in `src/a2kay/core/schema.py`
- [x] 1.2 Run existing statements/schema tests to confirm no regression, add a test asserting `attributed_to` validates alongside `content`/`evidence`

## 2. Ontology: signal kind

- [x] 2.1 Create `src/a2kay/bootstrap/packs/kernel/ontology/signal.yml` (`file_pattern="{parent_path}/signals/{slug}.md"`, `shape: leaf`, `default_strength: asserted`, `supports_statements: true`, fields `title`(required)/`date`/`status`/`aliases`)
- [x] 2.2 Create `src/a2kay/bootstrap/packs/kernel/templates/signal.md` (no dead `{{ now }}`/`{{ parent }}`/`{{ n }}` placeholders — context is only ever the merged frontmatter + slug)
- [x] 2.3 Add `signal` to `src/a2kay/bootstrap/packs/kernel/pack.yml` `kinds:`

## 3. Ontology: purchase_list kind

- [x] 3.1 Create `src/a2kay/bootstrap/packs/kernel/ontology/purchase_list.yml` (`file_pattern="{parent_path}/purchase-lists/{slug}.md"`, `shape: leaf`, `supports_statements: true`, fields `title`(required)/`status`)
- [x] 3.2 Create `src/a2kay/bootstrap/packs/kernel/templates/purchase_list.md` (no dead placeholders)
- [x] 3.3 Add `purchase_list` to `src/a2kay/bootstrap/packs/kernel/pack.yml` `kinds:`

## 4. Relations: research and project gain signal + purchase_list

- [x] 4.1 Add `signal: 0..n` and `purchase_list: 0..n` to `allowed_relations` in `src/a2kay/bootstrap/packs/kernel/ontology/research.yml`
- [x] 4.2 Add the same two relations to `src/a2kay/bootstrap/packs/kernel/ontology/project.yml`
- [x] 4.3 Add the same two relations to `src/a2kay/bootstrap/packs/k/ontology/research.yml` (full-file override — must be duplicated, confirmed via diff against kernel that k does not merge)
- [x] 4.4 Add the same two relations to `src/a2kay/bootstrap/packs/k/ontology/project.yml`

## 5. Verification

- [x] 5.1 `make check` passes across the whole codebase (879 passed)
- [x] 5.2 Manually create one `signal` and one `purchase_list` under a scratch research/project in a throwaway vault (or existing test fixture) to confirm file_pattern resolution, statements validation, and basis computation behave as specified
- [x] 5.3 Confirm `graph_validate_vault` reports no schema findings against the updated `a2kay-vault` ontology sync
