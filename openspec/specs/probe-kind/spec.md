# probe-kind Specification

## Purpose
The `probe` kind: a test of one or more claims whose possible outcomes were written down before it ran, so its result cannot be reinterpreted afterwards.

## Requirements

### Requirement: A probe tests claims and records its result

The kernel pack SHALL ship a `probe` kind nested under a project or research, with fields `title` (required), `tests` (`list[link[claim]]`, required), `settles` (`link[question]`), `result` (`list[link[signal]]`) and `status` (enum `open | running | done | abandoned`, default `open`).

#### Scenario: A probe of a claim
- **WHEN** a probe is created with `tests: ["[[claim/12]]"]` under `project/160`
- **THEN** the write succeeds and claim 12 lists the probe among its backlinks

### Requirement: Outcomes are written before a probe runs

A probe whose `status` is `running` or `done` SHALL have a body containing an `## Outcomes` section; a probe whose `status` is `done` SHALL carry `result`.

#### Scenario: Running without outcomes
- **WHEN** a probe with no `## Outcomes` section is updated to `status: running`
- **THEN** the write is refused with reason `missing_section` naming `## Outcomes`
