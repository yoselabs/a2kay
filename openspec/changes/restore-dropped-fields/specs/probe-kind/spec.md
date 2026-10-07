## MODIFIED Requirements

### Requirement: A probe tests claims and records its result

The kernel pack SHALL ship a `probe` kind nested under a project or research, with fields `title` (required), `tests` (`list[link[claim]]`, required), `settles` (`list[link[question]]`: the questions its result answers), `result` (`list[link[signal]]`) and `status` (enum `open | running | done | abandoned`, default `open`).

#### Scenario: A probe of a claim
- **WHEN** a probe is created with `tests: ["[[claim/12]]"]` under `project/160`
- **THEN** the write succeeds and claim 12 lists the probe among its backlinks


#### Scenario: A probe settles two questions
- **WHEN** a probe is created with `settles` naming two questions
- **THEN** both questions' backlinks list the probe
