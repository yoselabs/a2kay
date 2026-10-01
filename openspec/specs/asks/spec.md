# asks Specification

## Purpose
How a2kay asks its owner a question it cannot answer itself — which entity a dropped file
belongs to, whether a document backs a claim — and how the answer comes back. An ask is an
entity of the core kind `ask`: listed by `intro`, announced once in a tool result, and
deleted by the job that asked once its answer is applied.

## Requirements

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

### Requirement: A field can be limited to the values of another field

A field MAY declare `one_of: <field>`, naming a `list[string]` field of the same kind. When both
are present and the list is non-empty, a value outside the list SHALL be refused with the
`not_an_option` check (block). The `ask` kind's `answer` declares `one_of: options`, so an ask
with options accepts only one of them, and an ask without options accepts any answer.

#### Scenario: An answer is an ordinary update

- **GIVEN** an open ask with options `accept` and `reject`
- **WHEN** the owner updates it with `answer: reject`
- **THEN** the ask records the answer
- **AND** an update with `answer: maybe` is refused with `not_an_option`

### Requirement: A tool result says when a new ask appeared

The agent MCP server SHALL keep, per session, the highest ask id it has announced and the time it
last reminded the session of open asks. On a session's first tool call the announced id SHALL
start at the newest existing ask. A tool result SHALL carry one notice line naming every ask with
a higher id (`1 new ask: <question>`), and the announced id SHALL advance. When no ask is new and
no reminder was given in the last 30 minutes, the result SHALL carry the number of open asks, if
any. Otherwise a tool result SHALL carry no notice.

#### Scenario: A new ask is announced once

- **GIVEN** a session that has made a tool call, and a job then creates an ask
- **WHEN** the session makes two tool calls
- **THEN** the first result carries `1 new ask: <question>` and the second carries nothing

#### Scenario: Postponed asks do not repeat

- **GIVEN** 70 open asks and a session that was reminded of them
- **WHEN** the session makes ten tool calls within 30 minutes
- **THEN** none of the results carries a notice

#### Scenario: A reminder after 30 minutes

- **GIVEN** a session reminded of 70 open asks 31 minutes ago
- **WHEN** it makes a tool call
- **THEN** the result carries `70 open asks`
