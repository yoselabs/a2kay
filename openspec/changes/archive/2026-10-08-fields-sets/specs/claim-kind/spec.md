## MODIFIED Requirements

### Requirement: A claim is a proposition with a status and evidence

The kernel pack SHALL ship a `claim` kind with fields `title` (required), `status` (enum `open | supported | contested | refuted | retired`, default `open`), `evidence`, `counter_evidence` and `rejected_evidence` (each `set[link[signal|source|call|artifact]]`; the last holds documents the owner said do not bear on it), `depends_on` and `contradicts` (each `set[link[claim]]`), `expires` (date) and `superseded_by` (`link[claim]`). `about` is the base field every kind inherits. A claim SHALL NOT declare `refuted_by`. Its guidance SHALL name the body sections Claim, Reasoning, Falsifier, Cheapest test, If true then, and Trail.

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
