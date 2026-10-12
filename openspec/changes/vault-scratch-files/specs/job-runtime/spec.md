## ADDED Requirements

### Requirement: A job run writes no bytecode into the vault

The job subprocess SHALL run with Python's bytecode cache off (`PYTHONDONTWRITEBYTECODE=1`), for
a scheduled run, a triggered run and a run by hand alike, so a job run creates no file in the
vault but what the job writes through its ctx. Boot recovery treats `.a2kay/` as the owner's
config, so a bytecode file there would otherwise be committed at the next start.

#### Scenario: A scheduled run leaves no bytecode, and a restart commits none

- **GIVEN** a trusted vault with one job, served with its job runtime and its history in git
- **WHEN** the scheduler runs the job
- **THEN** the vault holds no `.a2kay/jobs/__pycache__/`
- **AND** after the server stops and starts again, no `.pyc` file is in the vault's history

#### Scenario: A run by hand leaves no bytecode

- **GIVEN** a trusted vault with one job and no server
- **WHEN** the owner runs `a2kay admin run_job --name <job>`
- **THEN** the vault holds no `.a2kay/jobs/__pycache__/`
