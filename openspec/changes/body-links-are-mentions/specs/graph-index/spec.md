## MODIFIED Requirements

### Requirement: Edges carry origin, source_span, and confidence

The system SHALL store every graph edge with these fields: `origin` (one of `wikilink`, `frontmatter_ref`, `pending`; reserves `extracted`, `proposed` for v0.2+), `source_span` (file path + start_char + end_char), `confidence` (float 0..1 or null; null for explicit links), `source_node`, `target_node` (nullable when pending), `edge_type`.

`edge_type` names the **kind of claim**: a declared relation's name (`about`, `supported_by`, `attributed_to`, `references`), a structural relation (`contains`, `contained_in`, `of`, `attachment_of`, `has_statement`), or `mention` for a link written in the document body. `origin` and `authored` separately name **how the reference was spelled**, where `wikilink` means it was authored as `[[…]]`. The two axes are independent: a frontmatter relation authored as `[[…]]` has a relation name for `edge_type` and `wikilink` for `origin`. `wikilink` SHALL NOT be used as an `edge_type`.

#### Scenario: Wikilink edge populated

- **GIVEN** ADR-0001 body contains `[[a2kit]]` at char offset 1234..1241
- **WHEN** the vault is indexed
- **THEN** an edge exists with `source_node=adr:0001`, `target_node=a2kit`, `edge_type=mention`, `origin=wikilink`, `source_span={file: "…/0001.md", start_char: 1234, end_char: 1241}`, `confidence=null`

#### Scenario: Pending ref records target name

- **GIVEN** ADR-0001 body contains `[[Globex]]` and no entity with id `globex` exists
- **WHEN** the vault is indexed
- **THEN** an edge exists with `source_node=adr:0001`, `target_node=null`, `edge_type=mention`, `origin=pending`, `target_name_text="Globex"`

#### Scenario: A declared relation keeps its relation name even when spelled as a link

- **GIVEN** a statement whose `about` field is authored as `[[project/136]]`
- **WHEN** the vault is indexed
- **THEN** the edge has `edge_type=about` and `origin=wikilink`
- **AND** no edge for it has `edge_type=mention`

#### Scenario: Stored wikilink edge types are migrated

- **GIVEN** a graph database written before this change, holding edges with `edge_type='wikilink'`
- **WHEN** the store opens and runs its schema migration
- **THEN** every such row has `edge_type='mention'`
- **AND** running the migration a second time changes nothing
