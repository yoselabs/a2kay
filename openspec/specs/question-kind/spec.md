# question-kind Specification

## Purpose
The `question` kind: an unknown — one that blocks work, one we must ask someone, or a tension between two claims — and what answered it.

## Requirements

### Requirement: A question has a kind, positions and an answer

The kernel pack SHALL ship a `question` kind, placed at the root (`Questions/`) or under a container, with fields `title` (required), `kind` (enum `blocking | request | tension`, required), `about` (`list[link[any]]`), `positions` (`list[link[claim|option]]`), `addressed_to` (`link[person|company]`), `answered_by` (`link[decision|probe|signal]`) and `status` (enum `open | answered | dissolved`, default `open`).

#### Scenario: A request to a client
- **WHEN** a question is created with `kind: request`, `addressed_to: "[[company/76]]"` under `project/134`
- **THEN** the write succeeds and the question is listed as open on project 134

#### Scenario: A tension names two claims
- **WHEN** a question is created with `kind: tension` and `about` holding two claims
- **THEN** both claims list the question among their backlinks

### Requirement: An answered question names its answer

A question whose `status` is `answered` SHALL carry `answered_by`.

#### Scenario: Answered without an answer
- **WHEN** a question is updated to `status: answered` with no `answered_by`
- **THEN** the write is refused with reason `required_field` naming `answered_by`
