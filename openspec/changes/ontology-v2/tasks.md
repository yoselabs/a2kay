## 1. Engine (tests first; existing kinds keep working)

- [ ] 1.1 Root-or-nested placement: a kind declares a root and a nested pattern; create picks by parent. Verify with new tests in `tests/services/files/test_naming.py` (root journal, nested journal, nested-only kind still `parent_required`).
- [ ] 1.2 Enforced enums: a value outside a field's enum is refused (`invalid_status` for `status`, `invalid_value` otherwise); a grace mark turns it into a warning. Verify with tests in `tests/services/test_validation*.py`.
- [ ] 1.3 Conditional requirements in a kind's field schema ("when F is V, require one of G…"), compiled to JSON Schema `if`/`then`, reported as `required_field`; meta-schema accepts and checks the declaration. Verify with unit tests on `field_schema` and a meta-schema test.
- [ ] 1.4 Kernel `sensitivity: normal | private` on every kind (base kind); `search`, `list` and `intro` omit private entities unless `include_private: true`; direct read works. Verify with router tests for each surface.
- [ ] 1.5 `duplicate_source`: two sources with one `url`, or two URL-less sources with one attachment sha256, are refused. Verify with a store test.
- [ ] 1.6 `probe_outcomes_missing`: a probe moved to `running` or `done` without an `## Outcomes` body section is refused. Verify with a test.
- [ ] 1.7 `claim_expired` warning computed at validation time from `expires`. Verify with a test using a fixed clock.

## 2. Kinds (packs)

- [ ] 2.1 Add `claim`, `option`, `question`, `probe`, `capture` YAMLs to the kernel pack with fields, enums, conditional requirements, guidance and `when_to_use` per design D4–D8. Verify `make check` meta-schema test passes and each spec scenario in `specs/*-kind/spec.md` has a test.
- [ ] 2.2 Change `signal`, `decision`, `source`, `artifact`, `journal`, `register`, `register_item`, `project`, `person`, `company` per design D5–D8 (kernel and k overrides). Verify with the scenarios in `specs/signal-kind`, `source-kind`, `journal-kind`, `register-kind`, `bootstrap-ontology`.
- [ ] 2.3 Delete `statement`, `scoping_doc`, `note`, `timeline`, `stage`, `purchase_list`, `dropped_file` from the packs and manifests; remove `statements:` fields from every kind. Verify the "Removed kinds are absent" scenario.
- [ ] 2.4 Strength ladder `felt < asserted < reported < documented < measured` on source, call, artifact, signal. Verify ordering test.

## 3. Jobs

- [ ] 3.1 `match_evidence` reads claims (open/contested, no evidence ≥ documented) and proposes `evidence` and `counter_evidence`. Verify `tests/services/jobs/test_match_evidence.py` rewritten to the claim scenarios.
- [ ] 3.2 `adopt_inbox` and `files/dropped.py` write `capture` (subtype file, source drop); an answered ask sets `absorbed_into` and `absorbed`. Verify the attachment-inbox scenarios.
- [ ] 3.3 `intro_regen` and `profile_regen` read `artifact` and `journal` instead of `note`. Verify their job tests and `job_kinds_missing` no longer fires on a kernel vault.
- [ ] 3.4 `extract_shared_sources` writes sources on the new ladder and respects `duplicate_source`. Verify its job test.

## 4. Tests and docs

- [ ] 4.1 Move the ~71 test files that use `note` as a generic kind to `artifact` at the root (`Docs/`); delete or rewrite the dedicated tests for statement, stage, timeline, purchase_list, dropped_file. Verify `make check` green.
- [ ] 4.2 Glossary: add claim, option, question, probe, capture, signal (new meaning), horizon, sensitivity, "decompose only on reference"; remove statement, scoping_doc, note, timeline, stage. Verify the glossary names every kind the kernel ships.
- [ ] 4.3 ADR 0043 "Ontology v2: one job per kind" recording D1–D3 and the reversed decisions (hypothesis as register_item, statement citations, confidence field). Verify the ADR file exists and is linked from the design.

## 5. Vault conversion

- [ ] 5.1 Admin `convert-ontology-v2` command, dry run by default, applying the mappings in `specs/ontology-v2-conversion`; rewrites links to converted entities; grace mark on converted entities. Verify with a fixture vault holding one of each v1 kind.
- [ ] 5.2 Dry run on `~/Workspaces/a2kay-vault`; write the per-mapping counts and the unmappable list to `docs/design/ontology-v2-conversion-report.md`. Verify the report exists; Alex reviews it.
- [ ] 5.3 After Alex approves, apply on the vault as one commit; replace the vault's `.a2kay/ontology` copy; run `a2kay doctor`. Verify no new `link_target` or broken-reference findings and one conversion commit in vault history.
