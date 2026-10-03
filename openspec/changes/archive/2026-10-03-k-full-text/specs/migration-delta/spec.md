## ADDED Requirements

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
