## ADDED Requirements

### Requirement: Statements reify into fileless statement nodes

The graph indexer SHALL derive, for each entry in a subject entity's `statements`
frontmatter field, one `statement` node with `type="statement"`, `title` equal to the
statement's `content`, and `path=NULL` (marking it fileless). The statement node is
derived, never authored: no `file_pattern` is registered for it, and it is fully
re-derived on `admin.reindex`.

#### Scenario: A subject's statements each become a node

- **GIVEN** a company entity whose frontmatter carries two `statements`, with `content`
  "Robin's employer" and "Contract is $5,500/mo gross"
- **WHEN** the vault is indexed
- **THEN** two nodes exist with `type="statement"`, `title` equal to each `content`, and
  `path` null

#### Scenario: Statement nodes rebuild from files

- **GIVEN** a subject with one statement, already indexed
- **WHEN** the graph sidecar is deleted and `admin.reindex()` is called
- **THEN** the same statement node is present again with the same URI

### Requirement: Statement node identity is deterministic over (subject, content)

Each statement node's URI SHALL be a deterministic function of its subject entity's URI and
the statement's `content` string, so a re-projection over an unchanged subject produces the
identical URI (no orphan, no duplicate). Editing a statement's `content` SHALL yield a
different URI; two statements with identical `content` on the same subject SHALL collapse to
one node.

#### Scenario: Reindex is stable

- **GIVEN** a subject with a statement, indexed once
- **WHEN** the vault is indexed a second time with no change
- **THEN** the statement node's URI is unchanged and no duplicate statement node exists

#### Scenario: Editing content changes identity and sweeps the old node

- **GIVEN** a subject with a statement whose `content` is "employer since 2017"
- **WHEN** the `content` is edited to "employer since 2018" and the subject is re-indexed
- **THEN** a statement node for the new content exists and no statement node for the old
  content remains

### Requirement: Statement edges connect subject, object, and evidence

For each derived statement node the indexer SHALL emit:
a `has_statement` edge from the subject to the statement node with `origin="derived"`;
an `about` edge from the statement node to the entity named by the statement's `link`;
and one `supported_by` edge from the statement node to each entity named in the statement's
`evidence` list. The `about` and `supported_by` edges SHALL resolve through the same
pending-and-promote path as any frontmatter reference: bound to the target when it exists,
or recorded with `origin="pending"` and `target_name_text` when it does not, so a
later-created target auto-binds on promotion. Absent `link` emits no `about` edge; empty
`evidence` emits no `supported_by` edge.

#### Scenario: A fully-linked statement emits all three edge kinds

- **GIVEN** a company statement with `content` "employer", `link` `[[Robin Vale]]`, and
  `evidence` `["[[acme-contract-scan]]"]`, where both targets already exist
- **WHEN** the vault is indexed
- **THEN** a `has_statement` edge runs subject→statement with `origin="derived"`
- **AND** an `about` edge runs statement→`Robin Vale`
- **AND** a `supported_by` edge runs statement→`acme-contract-scan`

#### Scenario: Missing evidence target is recorded as pending and later promotes

- **GIVEN** a statement whose `evidence` names `[[future-invoice]]`, which does not yet
  exist
- **WHEN** the vault is indexed
- **THEN** a `supported_by` edge exists with `origin="pending"` and
  `target_name_text="future-invoice"`
- **AND WHEN** an entity resolving to `future-invoice` is later created and its links are
  resolved
- **THEN** that `supported_by` edge binds to it with a non-null `target_uri`

#### Scenario: A statement with no link or evidence emits only the structural edge

- **GIVEN** a statement with `content` only, no `link`, no `evidence`
- **WHEN** the vault is indexed
- **THEN** exactly one edge originates at or points to its statement node — the
  `has_statement` edge from the subject — and no `about` or `supported_by` edge exists

### Requirement: Derived statement nodes are owner-scoped cleaned on re-index

The `node` table SHALL carry a nullable `derived_from` column holding the subject URI a
derived node was projected from (`NULL` for file-backed nodes), added by a guarded in-place
schema migration (a `SCHEMA_VERSION` bump) so an existing index upgrades without a full
rebuild. When a subject is re-indexed, the indexer SHALL delete every node with
`derived_from` equal to that subject's URI, together with those nodes' outgoing edges,
before re-deriving its statements — so removing or editing a statement leaves no orphan node
or edge on a live index.

#### Scenario: Existing index migrates in place

- **GIVEN** a graph index created before this change (no `derived_from` column)
- **WHEN** the store opens at the new schema version
- **THEN** the `derived_from` column is added in place (existing rows null) without a full
  rebuild

#### Scenario: Removing a statement removes its node and edges

- **GIVEN** a subject with two statements, indexed
- **WHEN** one statement is deleted from the frontmatter and the subject is re-indexed
- **THEN** only one statement node remains for that subject
- **AND** the removed statement's `about`/`supported_by` edges no longer exist

### Requirement: Derived nodes are never link-resolution targets

Link resolution SHALL exclude nodes whose `derived_from` is non-null, so a statement node
whose `title` (its `content`) coincides with a `[[wikilink]]` text can never satisfy that
link. File-backed nodes resolve exactly as before.

#### Scenario: A statement whose content matches a link text is not resolved

- **GIVEN** a statement node whose `content` is "Acme" and a separate file-backed
  company entity whose `title` is "Acme"
- **WHEN** a `[[Acme]]` reference is resolved
- **THEN** it resolves to the file-backed company, never to the statement node
