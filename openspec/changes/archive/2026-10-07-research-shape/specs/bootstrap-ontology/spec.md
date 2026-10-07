## REMOVED Requirements

### Requirement: A research carries its verdict and tags; a project its tags

**Reason**: a research's findings are claims and a `## Findings` body section, not a one-paragraph
`verdict`; research `tags` held 425 distinct values on 145 entities, 8 of which resolved to anything
(docs/design/ontology-relations.md §4.1). The owner's vault already declares neither.
**Migration**: replaced by "A research is a question and its findings" and "A project carries its
tags". Old K verdicts become `## Findings` sections in the a2kay-4865 pass.

## ADDED Requirements

### Requirement: A research is a question and its findings

The bundled `research` kinds (kernel and k) SHALL declare `horizon` (`bounded | ongoing`, as on a
project: an ongoing research has no done status) and `status` with the values `open`, `concluded`
and `dropped`, in the classes `open: [open]` and `done: [concluded, dropped]`. They SHALL NOT declare
`verdict` or `tags`. Their guidance SHALL say that the body opens with `## Findings` (a list of
insights, each linking a claim when one exists), then `## Question` (what the research is after and
where its edges are, since the title may name only a topic); that findings that could be wrong are
claims under the research; and that a cited document is one `source`.

#### Scenario: An ongoing research filters as open

- **GIVEN** a research with `horizon: ongoing` and `status: open`
- **WHEN** `find(type="research", where={"status": "@open"})` runs
- **THEN** the research is in the rows

#### Scenario: A verdict is no longer a field

- **WHEN** a research is created with `verdict: "Use the small one."` on a vault built from the kernel pack
- **THEN** the write is refused with `undeclared_field` naming `verdict`

### Requirement: A project carries its tags

The bundled `project` kinds SHALL declare `tags: list[string]`.

#### Scenario: Tags are a field, not extra

- **WHEN** a project is created with `tags: [pilot]`
- **THEN** the write is accepted with no `undeclared_field` finding

### Requirement: A reasoning part shows its status in a find row

The bundled `claim`, `question`, `option` and `probe` kinds SHALL declare `summary: [status]`, so
`find(parent=<research or project>, type=<kind>)` lists every part with its title and status in
one call. The `claim` guidance SHALL say that a claim's title states the claim and its scope in one
sentence, and that a paper yields only the claims we reason with, each pointing at the paper's one
`source`.

#### Scenario: A research's claims and their status in one call

- **GIVEN** a research with an open claim and a supported claim
- **WHEN** `find(parent=<the research>, type="claim")` runs
- **THEN** each row carries the claim's title and its `status`
