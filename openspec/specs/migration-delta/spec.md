# migration-delta Specification

## Purpose
Finds what of a source corpus is not yet in the vault and prepares it for import: links each vault container to the source folder it came from, sorts every source file by whether the vault holds it, and writes manifest skeletons for the files it does not.

## Requirements

### Requirement: Containers are linked to their source once, with a report

`a2kay-migrate link-sources` SHALL stamp `extra.k_source` on each project, research, person and company entity that has no `k_source` naming an existing source path, with the source folder (or single file) whose name, numeric prefix stripped, equals the entity's. When several candidates match, the one whose numeric prefix equals the entity's own folder's SHALL win. An entity with zero candidates, or several and no such winner, SHALL be left unchanged and listed in the report. Without `--apply` it SHALL write nothing; with it, every stamp SHALL land in one commit and other `extra` keys SHALL be kept.

#### Scenario: One match is stamped
- **GIVEN** research `Researches/005-alpha` with no `k_source`, and source folder `Researches/012-alpha`
- **WHEN** `link-sources --apply` runs
- **THEN** the research carries `k_source: Researches/012-alpha`

#### Scenario: Two matches are reported, not guessed
- **GIVEN** source folders `Projects/052-beta` and `Projects/052-beta-two` both stripping to the project's name
- **WHEN** `link-sources --apply` runs
- **THEN** the project is unchanged and the report lists both candidates

#### Scenario: A tie goes to the same number
- **GIVEN** project folder `Projects/079-factory` in the vault, and source folders `Projects/079-factory` and `Projects/160-factory`
- **THEN** the project is stamped with `Projects/079-factory`

#### Scenario: A k_source that names nothing is replaced
- **GIVEN** a company with `k_source: /`
- **WHEN** `link-sources --apply` runs and one source file matches
- **THEN** its `k_source` names that file

### Requirement: Every in-scope source file gets exactly one delta state

`a2kay-migrate delta` SHALL classify each source file under the scoped folders as one of: `excluded` (matched by the exclusion file or a built-in skip), `migrated` (an entity's `k_source` names the file), `covered` (under a linked folder, present at the baseline commit and unchanged), `edited` (migrated or covered, but its bytes differ from the baseline), `added` (under a linked folder, absent at the baseline), `unlinked` (under no linked folder). The report SHALL give counts per top folder and the files per state, written where `--report` says.

#### Scenario: A new folder is unlinked
- **GIVEN** `Researches/190-gamma/readme.md` and no entity linked to that folder
- **THEN** the file is `unlinked`

#### Scenario: A file added after the baseline is added
- **GIVEN** a research linked to `Researches/012-alpha`, and `Researches/012-alpha/new.md` absent from the baseline tree
- **THEN** `new.md` is `added`

#### Scenario: An edit after the baseline is edited
- **GIVEN** `Researches/012-alpha/readme.md` whose bytes differ from the baseline tree
- **THEN** it is `edited`

### Requirement: Excluded files are never opened

A path matching the exclusion file, or under a dot-folder, `node_modules`, `site-packages` or `__pycache__`, SHALL be classified `excluded` from its path alone; neither `delta` nor `prep` SHALL read its bytes.

#### Scenario: An excluded file is not read
- **GIVEN** an exclusion pattern `Projects/900-*/` and an unreadable file under `Projects/900-private/`
- **WHEN** `delta` runs
- **THEN** the file is `excluded` and the run succeeds

### Requirement: Prep writes manifest skeletons for unlinked files

`a2kay-migrate prep --select <glob>` SHALL write one manifest entry per `unlinked` source file matching the glob, with `target_kind` and `parent_source` from the default for its place (a research folder's readme → `research`; its other markdown → `artifact` under that research; `Inbox` → `capture`; `Calls` → `call`; `Journals` → `journal`; `Notes` and `Processes` → `artifact`). Frontmatter fields the kind declares SHALL be kept and all others moved under `extra.k_frontmatter`. A PDF in a research folder SHALL become an `artifact` entry carrying it as `attachment`. Files it cannot map SHALL be listed in the prep report, not dropped silently. Prep SHALL NOT write to the vault.

#### Scenario: A research folder becomes a research and its documents
- **GIVEN** unlinked `Researches/190-gamma/readme.md` and `Researches/190-gamma/axes/one.md`
- **WHEN** `prep --select 'Researches/190-*'` runs
- **THEN** the manifest holds a `research` entry for the readme and an `artifact` entry for `one.md` whose `parent_source` is the readme

#### Scenario: Undeclared frontmatter is kept aside
- **GIVEN** an inbox file with frontmatter `title: X` and `mood: calm`, and `capture` declares no `mood`
- **THEN** its entry has `title: X` and `extra.k_frontmatter.mood: calm`

#### Scenario: A file prep cannot map is reported
- **GIVEN** `Researches/190-gamma/data.csv`
- **THEN** no entry is written for it and the prep report lists it

### Requirement: A claim ledger becomes claims under its research

A research folder's `claims.yaml` SHALL become one `claim` entry per row, under the folder's research, with `source_path` `<ledger path>#<row id>`. Ledger status SHALL map `active` → `supported`, `contested` → `contested`, `superseded` → `retired`. The row's `id`, `confidence`, `volatility`, `topics`, `first_seen` and `last_verified` SHALL be kept under `extra.k_claim`; its sources and log SHALL be written into the body; its `depends_on`, `contradicts` and `superseded_by` SHALL become relations to the sibling rows.

#### Scenario: A superseded row is retired and points at its successor
- **GIVEN** a ledger row `C2` with status `superseded` and `superseded_by: C1`
- **THEN** its entry has status `retired` and a `superseded_by` relation to `<ledger>#C1`

### Requirement: A research keeps its own title, without the source's numbering

A research entry's title SHALL be the source's `title` with a leading `R165:` or `170:` style number removed; when the source has no title or a template placeholder, the folder's name SHALL be used, never the readme's first heading.

#### Scenario: Numbering is stripped
- **GIVEN** a research readme titled `R165: Testing strategies`
- **THEN** its entry's title is `Testing strategies`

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

### Requirement: A summary entity takes in the full K text it was made from

`a2kay-migrate fill-bodies` SHALL, for each entity one K file or one folder's readme stands behind, whose body holds under half of that file's text lines, write the vault body followed by K's link-translated body; SHALL keep K's frontmatter in `extra.k_frontmatter` when that key is absent; SHALL stamp the K version it took (`k_readme_blob` for a readme, else `source_hash` and `k_blob`); and SHALL leave an entity whose body already holds the text.

#### Scenario: A person July summarised
- **GIVEN** a person entity whose body is one summary line, made from `People/901-robin-vale` whose readme has five paragraphs
- **THEN** the body holds the summary line, then the five paragraphs, and `extra.k_readme_blob` names the readme's blob

#### Scenario: A second run fills nothing
- **GIVEN** a filled entity, K unchanged
- **THEN** the second run reports nothing to fill

### Requirement: Covered files no entity names are prepared, decisions and signals as their kinds

`a2kay-migrate prep --state covered` SHALL take covered files no entity names. Under a held project folder, a file declaring kind `decision` or `adr`, or under a `decisions/` folder, SHALL be a `decision`; one declaring kind `signal`, or under a `signal/` or `signals/` folder, SHALL be a `signal` when a date is found in `date`, `observed`, `created` or its name, else an artifact listed in the report.

#### Scenario: A decision July skipped
- **GIVEN** the vault holds `Projects/900-acme` and K has `Projects/900-acme/decisions/0001-go.md`
- **THEN** prep writes a `decision` entry with `parent_source: Projects/900-acme`

### Requirement: An unlinked project folder becomes a project with its documents

Prep SHALL place an unlinked `Projects/<n>-<name>/` readme as a `project` and every other markdown or PDF file of that folder as an artifact whose parent is the readme.

#### Scenario: A new project folder
- **GIVEN** unlinked `Projects/950-fabrikam/README.md` and `Projects/950-fabrikam/notes.md`
- **THEN** prep writes a `project` entry for the readme and an artifact entry for the notes with that readme as parent
