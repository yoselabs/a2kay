## ADDED Requirements

### Requirement: An ask is a question from the system to the owner

The system SHALL ship a core kind `ask` with fields `question` (string, required), `about`
(`list[link[any]]`), `options` (list of strings), `answer` (string, one of `options`) and `asked_by`
(string), its context in the body, stored under `Asks/`. An ask SHALL NOT appear in search results.
The asker SHALL read the answer, apply it and delete the ask.

#### Scenario: An answer is an ordinary update

- **GIVEN** an open ask with options `accept` and `reject`
- **WHEN** the owner updates it with `answer: reject`
- **THEN** the ask records the answer
- **AND** an answer outside `options` is refused

#### Scenario: Asks are not knowledge

- **GIVEN** an open ask whose question mentions "Acme"
- **WHEN** the vault is searched for "Acme"
- **THEN** the ask is not among the results

### Requirement: A tool result says when a new ask appeared

A session SHALL keep the time it was last told about asks. A tool result SHALL carry one notice
line when an ask was created after that time, and the time SHALL then advance. At most once every
30 minutes, the next tool result SHALL carry a line with the number of open asks. Otherwise a tool
result SHALL carry no notice.

#### Scenario: A new ask is announced once

- **GIVEN** a session, and a job creates an ask
- **WHEN** the session makes two tool calls
- **THEN** the first result carries `1 new ask: <question>` and the second carries nothing

#### Scenario: Postponed asks do not repeat

- **GIVEN** 70 open asks, all older than the session's last notice
- **WHEN** the session makes ten tool calls within 30 minutes
- **THEN** none of the results carries a notice
