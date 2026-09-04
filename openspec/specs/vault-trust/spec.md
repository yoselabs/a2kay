# vault-trust Specification

## Purpose
Jobs are code, and a vault can arrive from anywhere — so jobs are inert until the vault is explicitly trusted via a verb. Trust is content-hashed and recorded outside the vault, which means it cannot be granted by the vault to itself and does not survive the job content changing underneath it.

## Requirements
### Requirement: Jobs are inert until the vault is trusted

The runtime SHALL refuse to execute any job from a vault that has not been
explicitly trusted on the current machine. A cloned vault containing jobs is
inert: `list_jobs` works (AST-only), but `run_job` on an untrusted vault SHALL
fail with a clear, non-executing trust error.

#### Scenario: run_job on an untrusted vault is refused

- **WHEN** `run_job` is called on a vault with no trust record
- **THEN** it fails with a trust-required error
- **AND** no job code is executed

#### Scenario: listing is allowed without trust

- **WHEN** `list_jobs` is called on an untrusted vault
- **THEN** it succeeds (metadata via AST), establishing reviewability before trust

### Requirement: Trust is content-hashed and recorded outside the vault

A trust grant SHALL be keyed by vault path and a content hash of the vault's
job set, and recorded under `$A2KIT_CONFIG_HOME` (machine-local) — NEVER inside
`.a2kay/` or the vault's git history. Editing or adding a job changes the hash
and SHALL invalidate the existing grant, so modified jobs require re-trust
(direnv-style).

#### Scenario: trust is stored machine-local, not in the vault

- **WHEN** `trust_vault` grants trust
- **THEN** the record is written under `$A2KIT_CONFIG_HOME`
- **AND** nothing is written into the vault or `.a2kay/`

#### Scenario: editing a job invalidates trust

- **WHEN** a trusted vault's job file is modified
- **THEN** the recorded content hash no longer matches
- **AND** `run_job` is refused until `trust_vault` is run again

### Requirement: Trust is granted explicitly via a verb

`trust_vault` SHALL record trust for the current vault on this machine, and
`untrust_vault` SHALL revoke it. On an interactive surface the runtime MAY prompt
to trust on first use; on non-interactive/CI surfaces trust MUST be explicit
(no implicit grant).

#### Scenario: explicit trust then run

- **WHEN** `trust_vault` is called and then `run_job` for a valid job
- **THEN** the job executes

#### Scenario: untrust revokes execution

- **WHEN** `untrust_vault` is called after a grant
- **THEN** subsequent `run_job` calls are refused

