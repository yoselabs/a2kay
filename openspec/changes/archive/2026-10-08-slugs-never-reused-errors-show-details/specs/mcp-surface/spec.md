## ADDED Requirements

### Requirement: An error's text carries its hint and details

A failed MCP tool call's text content SHALL be the envelope's `message`, then a line `Hint: <hint>`
when there is one, then a line `Details: <details as JSON>` when there are any, the details cut at
2,000 characters with a note that the structured error holds all of them. `structured_content` SHALL
keep the whole envelope.

#### Scenario: A refused delete names who links to it
- **GIVEN** `project/2`'s body links `project/1`
- **WHEN** an agent calls `delete(ref="project/1")`
- **THEN** the error text names `project/2` and carries a `Hint:` line
