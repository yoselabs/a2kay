## MODIFIED Requirements

### Requirement: An ask is a question from the system to the owner

The system SHALL ship a core kind `ask` stored at `Asks/{id:03}-{slug}.md` with fields `title`
(string, required: the question), `about` (`list[link[any]]`), `options` (`list[string]`),
`answer` (string), `asked_by` (string: the job or engine part that asked) and `payload` (an
object: what the asker needs to apply the answer, which the owner does not edit), and its context
in the body. An ask is **open** while it has no `answer`. An ask SHALL NOT appear in search
results. The asker SHALL read the answer, apply it and delete the ask.

#### Scenario: Asks are not knowledge

- **GIVEN** an open ask whose question mentions "Acme"
- **WHEN** the vault is searched for "Acme"
- **THEN** the ask is not among the results
