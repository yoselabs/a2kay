## ADDED Requirements

### Requirement: A self-typed corpus the vault partly holds is prepared around what it holds

`a2kay-migrate prep-typed` SHALL skip every source file the vault already names in a `k_source`, including one fanned out to several entities, and list it in the report; SHALL not draft the readme of a project the vault already holds, and SHALL hang the folder's entries under that project; SHALL write a source field the mapping names as a body section; SHALL take a renamed field from the first of its source fields present; and SHALL skip any file under a folder segment matching a skip glob.

#### Scenario: A held source is skipped
- **GIVEN** the vault holds an entity with `k_source: Projects/900-acme/research/r1.md`
- **THEN** prep writes no entry for `research/r1.md` and the report lists it as already in the vault

#### Scenario: The held project parents the new entries
- **GIVEN** the vault holds the project with `k_source: Projects/900-acme` and the folder has `readme.md`
- **THEN** prep writes no entry for `readme.md`, and every entry's `parent_source` is `Projects/900-acme`

#### Scenario: A finding's evidence is readable
- **GIVEN** finding F1 with `evidence: [{quote: "Robin said it", source: Acme site}]`
- **THEN** its signal body has a `## Evidence` section holding the quote and its source

#### Scenario: A nested raw folder is skipped
- **GIVEN** `campaign/W1-raw/notes.md` and the skip glob `*-raw`
- **THEN** no entry is written for it and the report lists it as left in the source
