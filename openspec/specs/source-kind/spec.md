# source-kind Specification

## Purpose
The `source` kind — a citation as a top-level, reusable entity rather than a line inside one document's bibliography, so the same source is evidence-linked from many owners instead of being duplicated per consumer. Source declares a default evidence strength of `corroborated`, which an individual instance may override.

## Requirements
### Requirement: Source type is a top-level, reusable citation

The system SHALL register a `source` type with `file_pattern="Sources/{slug}.md"` (kernel) / `file_pattern="Sources/{id}-{slug}.md"` (`k` pack), `shape="leaf"` — a flat file, not a folder+README container (a `source` has no children of its own, so a container shape would be a `schema_shape_mismatch`). `source` lives top-level (a sibling of `Companies/`, `People/`, `Researches/`), not nested under the research/project that first cites it, so a single citation entity can be referenced by `evidence` links from statements on multiple, unrelated research/project/company/person entities without duplication.

#### Scenario: Source creation lands under Sources

- **WHEN** `entity.create(type="source", slug="pan-yang-2024-meta-analysis", frontmatter={"title": "Creatine and Cognition: A Meta-Analysis"})` is called on a kernel-only vault
- **THEN** the file is created at `Sources/pan-yang-2024-meta-analysis.md`
- **AND** on a `k`-pack vault, `entity.create(type="source", id="17", slug="pan-yang-2024", ...)` creates `Sources/17-pan-yang-2024.md`

#### Scenario: One source is evidence for statements on two different entities

- **GIVEN** a `source` entity exists at `Sources/17-pan-yang-2024.md`
- **WHEN** a statement on `research/1` and a statement on `research/44` both list `evidence: ["[[source/17]]"]`
- **THEN** both statements' `basis` derivation resolves to the same `source/17` node — no duplicate source entity is required per citing entity

### Requirement: Source fields

The system SHALL register `source` with fields: `id` (string, optional in the kernel pack, required in the `k` pack), `title` (string, required — the citation's title), `origin` (string, optional — author(s), publisher, or speaker), `date` (datetime, optional — publication/event date), `url` (string, optional — DOI, permalink, or web address), `note` (string, optional — a one-line annotation of why it was cited), `strength` (string, optional, enum `[corroborated, documented]` — an authored override of the kind default, matching `artifact`'s field), `aliases` (list[string], optional), `legal_name` (string, optional — the kernel identity-convention field every shipped kind declares). `source` SHALL NOT declare `supports_statements` — it is itself a citable leaf, not a container that accumulates its own findings.

#### Scenario: Minimal source is valid

- **WHEN** `entity.create(type="source", slug="example", frontmatter={"title": "Example Paper"})` is called
- **THEN** validation passes with only `title` populated

#### Scenario: Missing title is flagged

- **WHEN** `validate_entity("source", {"id": "example"}, body="")` is called with no `title`
- **THEN** the result carries a `required_field` finding naming `title` (project-wide required-field
  severity is `warn`, matching every other kind — this is not a `source`-specific carve-out)

### Requirement: Source declares a default evidence strength of corroborated

The system SHALL declare `default_strength: corroborated` on the `source` type (per the shipped `asserted < corroborated < documented` ladder, `core/basis.py`). A `source` — a citation you have not necessarily ingested or verified yourself — ranks one tier below `artifact`'s `documented` default (a document you actually possess). An authored `strength:` override on a specific `source` entity (e.g. `documented`, if the citation is itself an authoritative primary record) MAY exceed the kind default, consistent with the existing strength-resolution order (authored field > kind default).

#### Scenario: A source's evidence strength defaults to corroborated

- **GIVEN** a `source` entity with no authored `strength` field
- **WHEN** the vault is reindexed
- **THEN** the node's resolved `strength` property is `corroborated`

#### Scenario: A statement gains stronger basis once backed by an ingested artifact

- **GIVEN** a statement with `evidence: ["[[source/17]]"]` (resolves to `corroborated`, so `basis="corroborated"`)
- **WHEN** the paper is later ingested as `artifact/44` (default `documented`) and the statement's `evidence` list is updated to `["[[source/17]]", "[[artifact/44]]"]`
- **THEN** on the next reindex `basis` resolves to `documented` (best-evidence-wins over all resolved evidence) without any change to the existing `source/17` link

