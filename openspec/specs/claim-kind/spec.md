# claim-kind Specification

## Purpose
The `claim` kind: a proposition that could be wrong — a hypothesis, a finding, a need — with its evidence, counter-evidence, status and expiry, so an agent can answer "what do we believe and why".

## Requirements

### Requirement: A claim is a proposition with a status and evidence

The kernel pack SHALL ship a `claim` kind with fields `title` (required), `status` (enum `open | supported | contested | refuted | retired`, default `open`), `evidence`, `counter_evidence` and `rejected_evidence` (each `list[link[signal|source|call|artifact]]`; the last holds documents the owner said do not bear on it), `depends_on` and `contradicts` (each `list[link[claim]]`), `expires` (date) and `superseded_by` (`link[claim]`). `about` is the base field every kind inherits. A claim SHALL NOT declare `refuted_by`. Its guidance SHALL name the body sections Claim, Reasoning, Falsifier, Cheapest test, If true then, and Trail.

#### Scenario: A claim with evidence validates
- **WHEN** a claim is created with `title: "Clients lack an AI governance owner"` and `evidence: ["[[signal/acme-cio-said-no-owner]]"]`
- **THEN** the write succeeds and the claim's status is `open`

#### Scenario: Evidence must point at an evidence-capable kind
- **WHEN** a claim is created with `evidence: ["[[decision/0003-use-duckdb]]"]`
- **THEN** the write is refused with reason `link_target`

#### Scenario: A status outside the enum is refused
- **WHEN** a claim is created with `status: validated`
- **THEN** the write is refused with reason `invalid_status`

#### Scenario: refuted_by is no longer a claim field
- **WHEN** a claim is created with `refuted_by: ["[[signal/x]]"]`
- **THEN** the write is refused with reason `undeclared_field`

### Requirement: A claim sits at the root or under a container

A claim created without a parent SHALL be placed under `Claims/`; a claim created with a project or research parent SHALL be placed under that container's `claims/` folder.

#### Scenario: Root claim
- **WHEN** a claim titled "LLM agents cannot hold state across sessions" is created with no parent
- **THEN** its file is `Claims/<id>-llm-agents-cannot-hold-state-across-sessions.md`

#### Scenario: Nested claim
- **WHEN** a claim is created with parent `project/7`
- **THEN** its file is under `Projects/007-<slug>/claims/`

### Requirement: Expiry is read, not stored

Any entity whose `expires` date is in the past SHALL be reported by vault validation as `expired` (warn), naming the entity and the date, without its stored `status` changing.

#### Scenario: An expired finding
- **GIVEN** a supported claim with `expires: 2026-03-01`
- **WHEN** the vault is validated on 2026-10-02
- **THEN** an `expired` warning names the claim and the date, and its stored status stays `supported`

### Requirement: A refuted claim names its counter-evidence

A claim whose `status` is `refuted` SHALL carry a non-empty `counter_evidence`. A replaced claim is marked only by `superseded_by` on the old claim; there is no `superseded` status.

#### Scenario: Refuted without counter-evidence is refused
- **WHEN** a claim is updated to `status: refuted` without `counter_evidence`
- **THEN** the write is refused with reason `required_field` naming `counter_evidence`

#### Scenario: Refuted with counter-evidence is accepted
- **WHEN** a claim is created with `status: refuted` and `counter_evidence: ["[[signal/x]]"]`
- **THEN** the write succeeds

### Requirement: A claim says how sure we are

The kernel `claim` kind SHALL declare `confidence`, enum `low | medium | high`, optional: how sure we
are today, a judgement written beside the evidence.

#### Scenario: Low-confidence claims are one query
- **GIVEN** claims with `confidence` `low` and `high`
- **WHEN** `find(type="claim", where={"confidence": "low"})` is called
- **THEN** only the low-confidence claims are returned

#### Scenario: Another spelling is refused
- **WHEN** a claim is written with `confidence: M`
- **THEN** the write is refused with the valid values
