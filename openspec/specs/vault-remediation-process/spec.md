# vault-remediation-process Specification

## Purpose
The process discipline for a high-volume, human-gated remediation of an existing vault — not a code capability but the rules the campaign runs under. Every write follows the runbook's gap-class mapping, statement claims stay immutable during evidence backfill, the binary attachment pipeline is proven on a sample before batch use, remediation work is model-pinned away from the orchestrator, and completion is defined by independent QA rather than a worker's own report.


## Requirements

### Requirement: Gap classes are closed per the runbook mapping

Every remediation write SHALL follow `a2kay-vault/migration-runbook.md`:
axes/sub-corpus files become `scoping_doc` children (§3b), bulk sources become
`source` children (§3b), inline numbered decision registers become `decision`
children (§3b), final unique binaries become `artifact` entities with
`role: source` attachments (§4), and derived views (index tables, boards)
SHALL NOT be migrated (§3c).

#### Scenario: axes file becomes a scoping_doc

- **WHEN** a K research folder contains `axes/*.md` or bespoke sub-corpus
  analysis files
- **THEN** each file is created as one `scoping_doc` child of the matching
  vault research entity, content faithfully carried, cross-links resolved to
  real vault ids

#### Scenario: derived view is skipped

- **WHEN** a K file is an index/register table or generated board over other
  files
- **THEN** no entity is created for it and the skip is noted in the batch
  report

### Requirement: Statement claims are immutable during evidence backfill

The evidence backfill SHALL only add `evidence` entries to statements whose K
source carries citations; it SHALL NOT rewrite, rephrase, or delete existing
statement `content`.

#### Scenario: empty evidence array with known sourcing

- **WHEN** a vault statement has `evidence: []` and the originating K file
  cites sources for that claim
- **THEN** the statement gains the citations as `evidence` entries and its
  `content` is byte-identical before and after

### Requirement: Binary attachment pipeline is proven before batch use

The first binary `artifact` SHALL be created alone and verified
(`projection_status: done`, projected markdown body present) before any further
binaries are attached.

#### Scenario: pilot attachment fails

- **WHEN** the pilot attachment's projection reports `failed`
- **THEN** the remaining binary migrations are halted, the failure is recorded
  as a bead in a2kay's tracker (`bd`), and the other gap classes proceed unaffected

### Requirement: Remediation work is model-pinned away from the orchestrator

All bulk content passes SHALL run on `general-purpose` subagents with an
explicit `model` parameter (sonnet or opus); fork subagents SHALL NOT be used
for content processing.

#### Scenario: launching a remediation batch

- **WHEN** the orchestrator dispatches a batch
- **THEN** the Agent call specifies `subagent_type: general-purpose` and an
  explicit `model`, and the batch prompt references the runbook as its contract

### Requirement: Completion is defined by independent QA, not worker self-report

The change SHALL be considered complete only when an independent mechanical
re-census reports zero non-deferred gaps AND an independent fidelity re-grade
of the 10 largest folders reports no regressions and no C grades outside
known-deferred items.

#### Scenario: QA finds a residual gap

- **WHEN** the re-census finds a nonzero non-deferred gap count
- **THEN** a targeted fix batch runs for exactly that gap and QA re-runs;
  the change is not marked complete until the census is clean
