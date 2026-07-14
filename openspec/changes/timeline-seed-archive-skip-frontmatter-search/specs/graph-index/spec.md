# graph-index

## ADDED Requirements

### Requirement: The shared vault walk excludes a top-level `Archive/` folder

The single vault walk that both the graph indexer and the search indexer consume (`iter_indexable`
/ `_iter_md_files`) SHALL exclude any Markdown file whose vault-relative path begins with a
top-level `Archive/` segment, in addition to its existing exclusions (dot-directories and
`*.distilled.md` overlays). Because graph and search build from this one walk, both inherit the
exclusion. The exclusion keys on the first path segment only, so a folder named `archive` nested
deeper in the tree is still indexed.

#### Scenario: Archive files never become graph nodes

- **GIVEN** a file at `Archive/legacy/plan.md` and a normal entity at `Projects/136-a2kay/README.md`
- **WHEN** the graph index is (re)built
- **THEN** the project is a node and the `Archive/` file is not
- **AND** the same walk yields no `Archive/` path to the search indexer

#### Scenario: A deep archive-named folder is not excluded

- **GIVEN** a file at `Researches/159/archive/appendix.md`
- **WHEN** the vault is walked for indexing
- **THEN** the file is included (only a vault-root `Archive/` is skipped)
