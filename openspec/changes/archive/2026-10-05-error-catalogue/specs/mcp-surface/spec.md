## ADDED Requirements

### Requirement: Every error an MCP tool returns carries a catalogue code

Every failed MCP tool call SHALL return an error result whose structured content is
`{"error": <envelope v2>}` with a `code` from the error catalogue, and whose text content is
the envelope's `message`. No failure — typed, untyped, or a file that cannot be parsed —
SHALL reach the MCP client as an error without that envelope. This SHALL be enforced by a
test that drives each MCP tool into its failure paths and checks every returned code against
the catalogue.

#### Scenario: A failing tool returns a catalogued code

- **WHEN** any MCP tool fails
- **THEN** the result is an error whose structured content holds an envelope v2
- **AND** its `code` is listed in the catalogue

#### Scenario: An untyped failure still carries the envelope

- **GIVEN** a tool whose body raises a plain `ValueError`
- **WHEN** an MCP client calls it
- **THEN** the result is an error with `code == "internal_error"` and a `trace_id`, not a masked tool error
