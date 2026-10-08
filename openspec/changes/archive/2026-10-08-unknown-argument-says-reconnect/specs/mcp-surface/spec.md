## ADDED Requirements

### Requirement: An argument the tool does not have says the tool list is stale

A tool call naming an argument the tool does not have SHALL fail `unknown_argument`, with
`details.argument` and `details.tool`, a message saying the tool has no such argument, and a hint
telling the caller to reconnect the MCP server (`/mcp` in Claude Code) to refresh its tool list.
The server SHALL NOT accept the argument, whatever its value. When the call has other argument
faults too, `unknown_argument` SHALL be the one returned.

#### Scenario: A client with a cached schema sends a removed argument

- **WHEN** `update` is called with `unset: null` beside valid arguments
- **THEN** it fails `unknown_argument` naming `unset` and `update`, and the hint names `/mcp`
