## ADDED Requirements

### Requirement: A ratchet baseline grandfathers known drift

The system SHALL persist a ratchet baseline in the vault at `.a2kay/validation-baseline.yml`, a mapping of `relative/path.md -> [check_name, ...]` recording accepted, pre-existing block-severity violations. The baseline is git-versioned and travels with the vault. A block-severity violation on a node is considered **grandfathered** iff the pair `(relative_path, check_name)` appears in the baseline; otherwise it is **new**. The system SHALL evaluate the baseline read-only during gating and SHALL NOT mutate it as a side effect of validation or sync. When the baseline file is absent, every block-severity violation is treated as new.

#### Scenario: A baselined violation is not new

- **GIVEN** `.a2kay/validation-baseline.yml` lists `Projects/9-x/README.md: [required_field]`
- **AND** that node still has a block-severity `required_field` violation
- **WHEN** the gate evaluates that node
- **THEN** the `required_field` violation is grandfathered and reported as not-new

#### Scenario: An unbaselined violation is new

- **GIVEN** a node with a block-severity violation whose `(path, check)` is not in the baseline
- **WHEN** the gate evaluates that node
- **THEN** the violation is reported as new

### Requirement: The gate evaluates dirty nodes for new block violations

The system SHALL expose gate evaluation that, given a set of relative entity paths, reads each node from disk, runs `validate_entity`, keeps only block-severity results, and returns those whose `(path, check)` is not grandfathered by the baseline. Warn-severity results SHALL NOT be returned by the gate. The evaluation SHALL read the on-disk file (not a cached index) so an out-of-band edit is seen.

#### Scenario: Only block-severity, non-baselined violations are returned

- **GIVEN** a dirty node with one warn-severity finding and one new block-severity finding
- **WHEN** the gate evaluates it
- **THEN** only the block-severity finding is returned as a new violation

### Requirement: Operator can seed and re-tighten the baseline

The system SHALL provide a CLI-only `admin.baseline_validation` operation that scans the whole vault, computes every current block-severity violation, and writes the full `(path -> checks)` map to `.a2kay/validation-baseline.yml`, replacing any prior content. This accepts the current state of a messy vault and, re-run after a cleanup, drops entries that no longer apply.

#### Scenario: Seeding records current block violations

- **GIVEN** a vault with two nodes each carrying a block-severity violation and no baseline file
- **WHEN** `admin.baseline_validation` runs
- **THEN** `.a2kay/validation-baseline.yml` lists both nodes with their block checks
- **AND** a subsequent gate over those nodes reports no new violations
