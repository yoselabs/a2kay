## ADDED Requirements

### Requirement: A tool description names only tools an agent can call

Every MCP tool SHALL carry a non-empty description; the description is the verb's docstring.
A description SHALL NOT name another tool by its dotted audit or CLI spelling
(`router.verb`, such as `entity.read` or `ontology.describe`): MCP names are `{router}_{leaf}`,
and several dotted verbs are on no MCP surface at all. Both rules SHALL be pinned by a test over
the served `list_tools()`.

#### Scenario: No tool lacks a description

- **WHEN** the MCP tool list is inspected
- **THEN** every tool has a non-empty description

#### Scenario: No description names a dotted verb

- **WHEN** every MCP tool description is scanned for `admin.`, `entity.`, `graph.`, `meta.`,
  `ontology.` or `search.` followed by a verb name
- **THEN** none matches
