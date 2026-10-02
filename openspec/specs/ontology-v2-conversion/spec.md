# ontology-v2-conversion Specification

## Purpose
A one-shot, reviewable conversion of an existing vault from the v1 kinds (statement, scoping_doc, note, timeline, stage, purchase_list, dropped_file) to the v2 kinds, so no entity is left in a kind that no longer exists.

## Requirements

### Requirement: Conversion reports before it writes

A conversion command SHALL run in dry-run mode by default and report, per mapping, how many entities it would convert, create, move or delete, every value it cannot map, and the validation findings of the vault before and after. It SHALL write only when called with an explicit apply flag. The report SHALL be written outside the code repository.

#### Scenario: Dry run
- **WHEN** the conversion runs without the apply flag on a vault with 3 scoping_docs
- **THEN** it reports `scoping_doc → artifact: 3` and no file in the vault changes

### Requirement: Each v1 kind has one mapping

The conversion SHALL map:
- `scoping_doc` and `note` → `artifact` under the same parent (`doc_type: scoping` / `note` when none is set); a slug already taken by an artifact gets a `-2` suffix.
- `timeline` → deleted when its body holds nothing but headings and a `- Created.` line; otherwise → an artifact `doc_type: timeline` under the same parent, body verbatim.
- `purchase_list` → a `register` with `item_kind: purchase` under the same parent, each statement → a `register_item` (title = content, `about` = its link).
- `dropped_file` → `capture` (`unlinked` → `new`, `linked` → `absorbed` with `absorbed_into` from `belongs_to`).
- a `stage` folder → its children moved to the stage's parent with `stage` set to the stage's slug.
- a `decision` with status `Proposed` → an `option` with status `proposed` under the same parent; other decision statuses → lower case (`adopted` → `accepted`).
- a `signal` with no `date` → `date` from its `created` stamp; status `corroborated` → `live`.
- each `statements` entry:
  - with `evidence`, `attributed_to` or `link` → its own entity: a `signal` when it has `attributed_to` and its owner sits in a project or research (dated by the owner's `date` or `created`), otherwise a `claim` (status `supported` when it has evidence, else `open`), `about` its owner and its `link`, carrying `evidence`. A claim from a project or research nests there; from a decision, it nests in the decision's container and the decision links it in `based_on`; from a person or company, it sits at the root with the attribution in its body.
  - with none of those → a line in a `## Statements` section of its owner's body, verbatim, with its `citations` text on the line.
- a top-level key the v2 kind does not declare → moved under `extra`.

Every rewritten or moved file SHALL keep its `extra` (including `extra.k_source`).

#### Scenario: A referenced statement becomes a claim
- **GIVEN** a project with a statement `{content: "Acme runs 12k devices", link: "[[company/3|Acme]]"}`
- **WHEN** the conversion applies
- **THEN** a claim nested in the project holds that content with `about` naming the project and company 3, and the project has no `statements` field

#### Scenario: An unreferenced statement stays as text
- **GIVEN** a research with a statement `{content: "Prices doubled in 2025"}` and nothing else
- **WHEN** the conversion applies
- **THEN** the research body ends with a `## Statements` section holding `- Prices doubled in 2025`

#### Scenario: An empty timeline is deleted
- **GIVEN** a timeline whose body is `# Timeline\n\n## \n\n- Created.`
- **WHEN** the conversion applies
- **THEN** the timeline file is gone

### Requirement: Conversion leaves no value outside an enum and no unmet condition

The conversion SHALL map every stored value of an enum field to one the v2 kind accepts, using a declared table per kind, and SHALL check each converted entity against its v2 kind's conditions. A value with no mapping, or a condition it cannot meet (a superseded decision naming no successor), SHALL be listed in the report and SHALL block the apply until it is fixed in the vault or a mapping is added.

#### Scenario: A superseded decision with no successor stops the apply
- **GIVEN** a decision with `status: Superseded` and no `superseded_by`
- **WHEN** the conversion runs with the apply flag
- **THEN** nothing is written and the report names the decision

### Requirement: Conversion is safe to run on a live vault folder

The conversion SHALL refuse while a2kay serves the vault (the owner lock is held), and SHALL refuse when a file it would move, rewrite or delete has uncommitted changes, naming those files. It SHALL commit only the paths it wrote, moved or deleted, plus the vault's ontology folder, as one commit; any other uncommitted change in the vault stays uncommitted.

#### Scenario: An unrelated edit is left alone
- **GIVEN** an uncommitted edit to `roadmap.md`, which no mapping touches
- **WHEN** the conversion applies
- **THEN** `roadmap.md` is still modified and uncommitted, and the conversion commit does not contain it

#### Scenario: A dirty file in the way stops the apply
- **GIVEN** an uncommitted edit to a scoping_doc
- **WHEN** the conversion runs with the apply flag
- **THEN** nothing is written and the report names that file

### Requirement: Conversion installs the v2 ontology and leaves no new broken link

An applied conversion SHALL replace the vault's ontology folder with the v2 pack (removing the definitions of removed kinds), SHALL rewrite every link that named a converted entity (`[[scoping_doc/x]]` → `[[artifact/x]]`, `[[decision/N]]` → `[[option/M]]`, …), and SHALL report the validation findings before and after: no `link_target`, broken-reference or blocking finding may appear that the vault did not have before.

#### Scenario: Links follow the conversion
- **GIVEN** a decision linking `[[scoping_doc/scope-v2]]`
- **WHEN** the conversion applies
- **THEN** the decision links `[[artifact/scope-v2]]`, and the vault's ontology has no `scoping_doc` kind
