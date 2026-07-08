## ADDED Requirements

### Requirement: Node index canonicalizes evidence strength

The graph indexer SHALL resolve, for every entity node, an effective evidence
strength and store it as the node's `strength` property (on the generic `node_prop`
store). Resolution order: an authored `strength` frontmatter field whose value is a
known tier (`corroborated` or `documented`) wins; otherwise the entity's kind
`default_strength` if the kind declares one; otherwise the node has no effective
`strength`. A kind default therefore surfaces as a queryable `strength` property even
though it was never authored. A re-index recomputes it from the current frontmatter
and ontology.

#### Scenario: A kind default supplies a queryable strength

- **GIVEN** an `artifact` kind that declares `default_strength: documented` and an
  artifact entity with no authored `strength`
- **WHEN** the vault is indexed
- **THEN** `query(where={"strength": "documented"})` returns that artifact

#### Scenario: An authored strength overrides the kind default

- **GIVEN** an `artifact` entity whose frontmatter authors `strength: corroborated`
- **WHEN** the vault is indexed
- **THEN** `query(where={"strength": "corroborated"})` returns it and
  `query(where={"strength": "documented"})` does not

### Requirement: Statement basis is derived from resolved evidence strength

For each reified statement node the indexer SHALL derive a `basis` and store it as the
statement node's `basis` property. `basis` is the strongest tier among the strengths of
the nodes its `supported_by` edges resolve to, over the ordered scale
`asserted < corroborated < documented`. A statement with no resolved evidence (no
`supported_by` edge, all evidence pending, or every resolved evidence node having no
effective strength) SHALL have `basis` equal to `asserted`. Because `basis` is
recomputed whenever the subject is re-indexed, evidence that resolves on a later index
upgrades the statement's basis with no separate mechanism. Only statement nodes carry a
`basis` property.

#### Scenario: Documented evidence yields a documented basis

- **GIVEN** a statement whose `evidence` names an existing artifact node with
  effective strength `documented`
- **WHEN** the vault is indexed
- **THEN** the statement node's `basis` property is `documented`

#### Scenario: The strongest evidence wins

- **GIVEN** a statement with two resolved evidence nodes, one `corroborated` and
  one `documented`
- **WHEN** the vault is indexed
- **THEN** the statement node's `basis` property is `documented`

#### Scenario: No resolved evidence floors basis at asserted

- **GIVEN** a statement with no `evidence`, or whose only `evidence` target is still
  pending
- **WHEN** the vault is indexed
- **THEN** the statement node's `basis` property is `asserted`

#### Scenario: Basis upgrades when evidence resolves on a later index

- **GIVEN** a statement whose `evidence` names a `documented` artifact that does not
  yet exist, indexed once with `basis` `asserted`
- **WHEN** that artifact entity is created and the vault is re-indexed
- **THEN** the statement node's `basis` property is `documented`
