## ADDED Requirements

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

Step `dates` SHALL propose `created` from the first commit that added the entity's `k_source`
in the K repository (following renames; a folder takes its earliest file), else
`k_frontmatter.created`, when that moves `created` by more than a day; the git date wins when
both exist. It SHALL fill an empty declared date: decision `date` from `decided`, `date`,
`created` or a body `Date:` line; signal `date` from `observed`, `date_observed`, `date`;
capture `arrived_at` from `created`, `date`, else the K add date; journal `date` from the id.

#### Scenario: created comes from the K add commit

- **GIVEN** a K file first committed on 2026-03-14 and an entity from it created 2026-09-30
- **THEN** the lift proposes `created = 2026-03-14`

#### Scenario: A decision's date comes from decided

- **GIVEN** a decision with no `date` and `k_frontmatter.decided: 2026-07-02`
- **THEN** the lift proposes `date: 2026-07-02`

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
