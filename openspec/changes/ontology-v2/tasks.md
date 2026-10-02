## 1. Engine (tests first; existing kinds keep working)

- [x] 1.1 Root-or-nested placement: a kind declares a root and a nested pattern; create picks by parent. Verify with new tests in `tests/services/files/test_naming.py` (root journal, nested journal, nested-only kind still `parent_required`).
- [x] 1.2 Enforced enums: a value outside a field's enum is refused (`invalid_status` for `status`, `invalid_value` otherwise). Verify with `tests/services/test_enforced_enums.py`.
- [x] 1.3 Conditional requirements in a kind's field schema ("when F is V, require one of G…"), plus `require_section` and `disallow`; reported as `required_field` / `missing_section` / `invalid_status`; meta-schema checks the declaration; describe lists it. Verify with `tests/services/test_kind_conditions.py`.
- [x] 1.4 A kind declares `unique:` fields; a second entity with the same value is refused (`duplicate_value`) by both stores; `source` will declare `unique: [url]` in 2.2. URL-less sources are not compared by bytes (narrowed). Verify with `tests/services/test_unique_fields.py`.
- [x] 1.5 A probe moved to `running` or `done` without an `## Outcomes` section is refused — declared as a `require_section` condition on `probe` (lands with 2.1). Verify with a probe-kind test.
- [x] 1.6 `expired` warning in `validate_vault` for any entity past its `expires` date. Verify with `tests/routers/test_graph_router.py::test_an_entity_past_its_expires_date_is_reported`.

## 2. Kinds (packs)

- [x] 2.1 Add `claim`, `option`, `question`, `probe`, `capture` YAMLs to the kernel pack with fields, enums, conditional requirements, guidance and `when_to_use` per design D4–D8. Verify `make check` meta-schema test passes and each spec scenario in `specs/*-kind/spec.md` has a test.
- [x] 2.2 Change `signal`, `decision`, `source`, `artifact`, `journal`, `register`, `register_item`, `project`, `person`, `company` per design D5–D8 (kernel and k overrides). Verify with the scenarios in `specs/signal-kind`, `source-kind`, `journal-kind`, `register-kind`, `bootstrap-ontology`.
- [x] 2.3 Delete `statement`, `scoping_doc`, `note`, `timeline`, `stage`, `purchase_list`, `dropped_file` from the packs and manifests; remove `statements:` fields from every kind. Verify the "Removed kinds are absent" scenario.
- [x] 2.4 Strength ladder `felt < asserted < reported < documented < measured` on source, call, artifact, signal. Verify ordering test.

## 3. Jobs

- [x] 3.1 `match_evidence` reads claims (open/contested, no evidence ≥ documented) and asks supports / contradicts / unrelated, writing `evidence` / `counter_evidence` / `rejected_evidence`. Verify `tests/services/jobs/test_match_evidence.py` rewritten to the claim scenarios.
- [x] 3.2 `adopt_inbox` and `files/dropped.py` write `capture` (subtype file, source drop); an answered ask sets `absorbed_into` and `absorbed`. Verify the attachment-inbox scenarios.
- [x] 3.3 `intro_regen` and `profile_regen` read `artifact` instead of `note`. Verify their job tests and `job_kinds_missing` no longer fires on a kernel vault.
- [x] 3.4 `extract_shared_sources` writes sources on the new ladder (default `reported`, no change needed) and records a `duplicate_value` refusal per citation without aborting (existing behaviour). Verify its job test.

## 4. Tests and docs

- [x] 4.1 Tests that use `note` (and `statement`) as a generic kind get a test-only `note` and `statement` from `tests/fixture_kinds/`, installed into every test vault — moving them to `artifact` would fire the projection job in end-to-end tests. Delete or rewrite the dedicated tests for statement, stage, timeline, purchase_list, dropped_file; engine mechanisms stay tested on kinds the tests define. Verify `make check` green.
- [x] 4.2 Glossary: add claim, option, question, probe, capture, signal (new meaning), horizon, "decompose only on reference"; remove statement, scoping_doc, note, timeline, stage. Verify the glossary names every kind the kernel ships.
- [x] 4.3 ADR 0043 "Ontology v2: one job per kind" recording D1–D3 and the reversed decisions (hypothesis as register_item, statement citations, confidence field). Verify the ADR file exists and is linked from the design.

## 5. Vault conversion

- [x] 5.1 `a2kay-migrate convert-v2` (dry run by default): plans every mapping in `specs/ontology-v2-conversion` at file level (v1 kinds cannot load under the v2 store), refuses while the vault is served or when a file it touches is dirty, blocks on an unmapped enum value or unmet condition, installs the v2 ontology (removing removed kinds' files), rewrites links, keeps `extra`, commits only its own paths, and reports validation before and after. Verify with a fixture vault (fictional names) holding one of each v1 kind and each edge case: superseded decision without a successor, dateless signal, proposed decision with an inbound link, statement with only `link`, statement with `citations`, non-empty timeline, scoping_doc slug colliding with an artifact, purchase_list with items, an unrelated dirty file.
- [x] 5.2 Dry run on `~/Workspaces/a2kay-vault`; the full report (paths, titles) goes to the session scratchpad and to Alex, never into this repository; only counts may be quoted here. Verify Alex has the report.
- [ ] 5.3 After Alex approves and the blockers are fixed, apply on the vault; run `a2kay doctor`. Verify no new blocking, `link_target` or broken-reference finding, and one conversion commit holding only the conversion's paths.
