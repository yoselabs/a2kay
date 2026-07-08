## 1. Constitution read service (tests-first)

- [x] 1.1 Write failing tests: parse a `.a2kay/constitution.md` with `## global` +
      `## statements` into `{global_body, {scope: body}}`; absent file → empty result, no
      error; a `##`-less / malformed file degrades gracefully (empty or global-only).
- [x] 1.2 Add a stateless `constitution` read service (core or services) that reads the
      file per call and splits it by top-level `##` headings, isolating `global`. No
      persistence, no validation of heading-vs-field.
- [x] 1.3 Confirm the constitution file is indexer-skipped (assert no graph node / stats
      entry after reindex — reuse the `*.distilled.md` / `.a2kay/` skip path).

## 2. intro `constitution` section (discovery-handshake)

- [x] 2.1 Write failing tests: `intro` default call includes `constitution`; it carries
      the `global` body + the list of non-`global` scope headings but NOT the full body of
      scoped sections; absent file → null section; section filter still narrows.
- [x] 2.2 Add `constitution_section` to `discovery` and a `constitution` field on
      `IntroResult`; wire it into `MetaRouter.intro` and add `constitution` to
      `_ALL_SECTIONS`.

## 3. describe `constitution` field (ontology-engine)

- [x] 3.1 Write failing tests: `describe(company)` (declares `statements`) returns the
      `global` + `statements` bodies; `describe(note)` (no `statements`) omits the
      `statements` body but keeps `global`; absent file → null/empty; no error.
- [x] 3.2 Add a `constitution` field to `TypeDescription`; in `describe`, intersect the
      type's declared field names with the parsed scope headings and return `global` +
      matched section bodies (read service from task 1).

## 4. Bootstrap seed

- [x] 4.1 Write failing tests: `install_bootstrap` copies a pack `constitution.md` seed to
      `.a2kay/constitution.md` (reported copied); an existing file is skipped without
      `force`; overwritten with `force`. Parse the shipped seed and assert the two
      `statements` rules + a `global` section are present.
- [x] 4.2 Author `constitution.md` seed in the pack(s) (statements rules + empty global,
      per design D-D seed content) and extend the `install_bootstrap` copy plan to include
      it (skip-if-exists / later-pack-overrides, mirroring the templates payload).

## 5. Wire-up + gate

- [x] 5.1 Update the affected spec baselines note / any surface-invariant test that
      enumerates intro sections (confirm no MCP tool-count change — `constitution` is a
      section/field, not a verb).
- [x] 5.2 `make check` green across the codebase (no carve-outs). `openspec validate
      ingestion-constitution --strict` passes.
- [x] 5.3 Refresh the served vault's constitution seed (`install_bootstrap force` or a
      manual seed drop) and live-verify via MCP: `intro` shows the constitution spine;
      `describe(company)` returns the statement rules.
