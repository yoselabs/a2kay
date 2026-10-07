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

### Requirement: The content lift is a report until a step is applied

`a2kay-migrate lift --source <K> --report <file>` SHALL read the vault, the K tree and the K
repository's git log, and write a report holding, per step, the count of proposed changes and
a sample of at most ten, each as an entity ref and the field names it changes. The report and
the console SHALL name no body text, person name or folder slug. Without `--apply` the
command SHALL write no file other than the report: not in the vault, not in the K tree, and no
derived store. `--apply --step <step>` SHALL write that one step's changes through the entity
verbs, with the vault's validation, as one commit; `created` and the `updated` the update
moved go back through the store's `restamp`.

#### Scenario: A dry run writes nothing

- **GIVEN** a vault and a K tree with liftable values
- **WHEN** `lift` runs without `--apply`
- **THEN** every file of the vault and the K tree is byte-for-byte unchanged
- **AND** the report exists and lists counts per step

#### Scenario: An applied step writes only that step

- **WHEN** `lift --apply --step aliases` runs
- **THEN** the proposed aliases are on the entities
- **AND** no title, date or link was changed

### Requirement: K codes and folder names become aliases, collisions are reported

Step `aliases` SHALL propose, for a research `R<n>` and `R<nnn>`, for a project `P<n>` and
`P<nnn>` (from `k_frontmatter.id`, else the K folder number), for a ledger claim under a coded
research `R<n>#<claim id>`, for an entity whose `k_frontmatter.id` is a self-typed id (`S257`)
that id bare and prefixed by the code of the nearest coded research or project above it
(`P160:S257`), every alias K's own frontmatter listed, and the K folder name. An alias another
entity already answers to, or that two entities would both receive, SHALL be reported as a
collision by refs and never written. The later steps resolve names with the proposed aliases.

#### Scenario: A research gets its code

- **GIVEN** a research made from `Researches/042-agent-harness` with `k_frontmatter.id: 42`
- **THEN** the lift proposes aliases `R42`, `R042` and `042-agent-harness`

#### Scenario: Two projects with one code collide

- **GIVEN** two projects whose K folders are both numbered 052
- **THEN** `P52` is reported as a collision naming both refs and proposed for neither

### Requirement: Dates come out of extra and created from the K history

Step `dates` SHALL read a K value from the K file's own frontmatter first, then from
`extra.k_frontmatter`. It SHALL propose `created` as the earlier of the first commit that added
the entity's `k_source` in the K repository (following renames; a folder takes its earliest
file) and the K `created`, when that moves `created` by more than a day. It SHALL never propose
a `created` later than the entity's `updated`, and SHALL propose `updated` for an entity whose
`created` is later. It SHALL fill an empty declared date: decision `date` from `decided`,
`date`, `created` or a body `Date:` line; signal `date` from `observed`, `date_observed`,
`date`; capture `arrived_at` from `created`, `date`, else the K add date, else, for a K file
with no history, the file's birth time; call `recorded_at` from `recorded_at`, `date`, else
the date its id starts with; journal `date` from the id. A capture whose `arrived_at` is the day
of its K add commit SHALL take a K `created` or `date` more than a day earlier.

#### Scenario: created comes from the K add commit

- **GIVEN** a K file first committed on 2026-03-14 and an entity from it created 2026-09-30
- **THEN** the lift proposes `created = 2026-03-14`

#### Scenario: A decision's date comes from decided

- **GIVEN** a decision with no `date` and `k_frontmatter.decided: 2026-07-02`
- **THEN** the lift proposes `date: 2026-07-02`

#### Scenario: created comes from the K file when extra lost it

- **GIVEN** a K file whose frontmatter says `created: 2026-05-09`, added in a bulk commit on
  2026-07-14, and an entity from it whose `extra.k_frontmatter` has no `created`
- **THEN** the lift proposes `created = 2026-05-09` and decision `date: 2026-05-09`

#### Scenario: An arrival at a bulk commit's day takes the earlier K date

- **GIVEN** a capture with `arrived_at: 2026-07-14`, its K file added on 2026-07-14 and saying
  `created: 2026-05-24`
- **THEN** the lift proposes `arrived_at: 2026-05-24`

#### Scenario: A capture with no K history arrives when its file was born

- **GIVEN** a capture from the ignored K file `Untitled 15.md`, born 2026-04-28
- **THEN** the lift proposes `arrived_at: 2026-04-28`

#### Scenario: A call takes the date its id starts with

- **GIVEN** call `2026-03-10_11-57-39_transcript` with no `recorded_at` and no K date
- **THEN** the lift proposes `recorded_at: 2026-03-10`

#### Scenario: created is never after updated

- **GIVEN** an entity with no K source, `created` later than its `updated`
- **THEN** the lift proposes `created` equal to its `updated`

### Requirement: Call attendees become links

Step `attendees` SHALL match each entry in a call's `k_frontmatter.participants`/`people`,
`projects`/`project` and `companies` to exactly one person, project or company by title or
alias — an entry's `slug`, then `name`, then `email` — and propose the matches as the call's
`people`, `projects` and `companies` links. A participant marked `present: false` and an
enricher match with `confidence` below 0.5 SHALL be skipped and counted. Unmatched and
ambiguous entries SHALL be counted and listed by call ref. The applied step SHALL refuse when
the vault's ontology does not declare those fields as links.

#### Scenario: A unique name becomes a people link

- **GIVEN** a person `Robin Vale` and a call whose K participants are `Robin Vale` and `Speaker 2`, both present
- **THEN** the lift proposes `people: [[person/1|Robin Vale]]` and counts one unmatched name

#### Scenario: A K folder slug finds its project through the new alias

- **GIVEN** a project from `Projects/052-acme-rollout` and a call whose K projects hold `{name: Acme Rollout Programme, slug: 052-acme-rollout, confidence: 0.8}`
- **THEN** the lift proposes the call's `projects` link to that project

### Requirement: Titles come from K names and headings, not slugs

Step `titles` SHALL propose a title only where the current one is derived from a slug or file
stem: a research or project from K's `name`/`title` without its numbering, else the body's
first heading without its code prefix; a call `Call YYYY-MM-DD HH:MM · <first project or two
people>`; a journal its date and first non-template heading.

#### Scenario: A slug title is replaced by K's name

- **GIVEN** a research titled `agent harness` from `Researches/042-agent-harness` with `k_frontmatter.name: Agent harnesses`
- **THEN** the lift proposes `title: Agent harnesses`

#### Scenario: A hand title is left alone

- **GIVEN** a research titled `Harness survey, revised`
- **THEN** no title is proposed for it

### Requirement: Duplicates are reported with a survivor, dead links are anchored

Step `duplicates` SHALL report groups of likely duplicates with a proposed survivor (more
backlinks; tie → older id) and write nothing. Step `links` SHALL rewrite a prose markdown link
to a K `.md` path that resolves, through the `k_source` index, to exactly one entity into
`[[type/id|label]]`, and count the rest.

#### Scenario: The survivor has more backlinks

- **GIVEN** two companies `Fabrikam`, one linked from three entities and one from none
- **THEN** the report proposes the linked one as survivor

#### Scenario: A relative K link becomes an anchored link

- **GIVEN** a research from `Researches/042-agent-harness` whose body has `[spec](../043-zephyr/readme.md)`, and a research from `Researches/043-zephyr`
- **THEN** the lift proposes the body link `[[research/2|spec]]`

### Requirement: the content lift keeps one copy of a doubled body

The content lift SHALL have a `bodies` step. Where an entity's body is text followed by its K
file's text (from the K file's first `# heading` line), the step SHALL keep the K text, and SHALL
move each part of the text before it (the preamble and each section) after the K text, under
`## From the July summary` with its heading one level deeper, unless the K text covers the part:
at least three quarters of its words occur in the K text and it links no entity the K text does
not link. A text before the K text shaped like a frontmatter block SHALL leave the entity
unchanged and be counted.

#### Scenario: a summary the K text covers is dropped

- **GIVEN** an entity whose body is a short summary followed by its K file's text, and every summary part's words occur in the K text
- **WHEN** the `bodies` step is planned
- **THEN** the new body is the K text alone

#### Scenario: what only the summary says is kept

- **GIVEN** a summary part the K text does not cover, or that links an entity the K text does not link
- **WHEN** the `bodies` step is planned
- **THEN** the part follows the K text under `## From the July summary`

#### Scenario: a leftover frontmatter block is no summary

- **GIVEN** an entity whose body is a `key: value` block followed by its K file's text
- **WHEN** the `bodies` step is planned
- **THEN** the entity is not changed and the step counts it as skipped
