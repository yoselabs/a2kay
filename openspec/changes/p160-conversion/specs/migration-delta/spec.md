## ADDED Requirements

### Requirement: A self-typed corpus is prepared by its own mapping

`a2kay-migrate prep-typed --folder <path>` SHALL write one manifest entry per file of the folder that declares a mapped `kind:`, with the v2 kind, fields and links of the corpus's mapping table, under the folder's project; split the tension register into one `question` of kind `tension` per section; write documents as artifacts; skip derived indexes, code and wire dumps; and keep every source field under `extra.k_frontmatter`.

#### Scenario: A hypothesis becomes a claim with typed links
- **GIVEN** hypothesis H1 with `supported_by: [S1, H2]` and `contradicted_by: [S2]`
- **THEN** its claim entry relates `evidence` → S1's entry, `depends_on` → H2's, `counter_evidence` → S2's

#### Scenario: An inverse field is written on its target
- **GIVEN** signal S1 with `feeds: [H1]`, and H1 not listing S1
- **THEN** H1's claim entry relates `evidence` → S1's entry

#### Scenario: A tension section becomes a question
- **GIVEN** `tensions.md` with `## T2 — Is X real — **CLOSED**`
- **THEN** an entry `tensions.md#T2` of kind `question`, `kind: tension`, status `answered`

#### Scenario: A dangling id is reported
- **GIVEN** H1 with `supported_by: [S99]` and no S99 file
- **THEN** the prep report lists `H1 → S99` and no relation is written for it
