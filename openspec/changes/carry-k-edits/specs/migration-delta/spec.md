## ADDED Requirements

### Requirement: K edits are carried into the entity made from the file

`a2kay-migrate carry-edits` SHALL, for each in-scope K file that one vault entity names in `k_source` and that differs from the version the vault last took in, three-way merge K's body change into the entity's body; SHALL write the merged body and stamp `extra.source_hash` and `extra.k_blob` only when the merge is clean; SHALL write nothing for a conflict; and SHALL report conflicts, frontmatter changes, files several entities hold, and edited files no entity names.

#### Scenario: A K edit away from the vault's own edits is carried
- **GIVEN** a vault body that is the baseline body plus a `Related:` line, and K's current file adds a paragraph at the end
- **THEN** the entity body holds the `Related:` line and the new paragraph, and `extra.k_blob` is the current file's blob id

#### Scenario: An overlapping edit is a conflict
- **GIVEN** the vault and K both changed the same line
- **THEN** the report lists the file as a conflict and the entity is unchanged

#### Scenario: A second run carries nothing
- **GIVEN** a file carried once and unchanged in K since
- **THEN** the second run neither writes nor lists it as carried

### Requirement: An edited file July never migrated is prepared under its held folder

`a2kay-migrate prep --state edited` SHALL take the edited files no entity names and write each as an artifact whose parent is the nearest folder the vault holds; SHALL leave that folder's readme, `CLAUDE.md`, `_index.md` and non-markdown files in the source and report them.

#### Scenario: A project note July skipped
- **GIVEN** the vault holds `Projects/900-acme` and K edited `Projects/900-acme/notes.md` since the baseline
- **THEN** prep writes an artifact entry for it with `parent_source: Projects/900-acme`, and none for `README.md`
