# Tasks

## Enable (shipped default)

- [x] `Dockerfile`: CMD passes `--internal-uds /tmp/a2kay-spoke.sock`; update the line-12 "opt in once a runner exists" comment to state the runner exists and is enabled
- [x] `docs/deploy.md`: replace the "no in-container job runner yet" guidance — the image runs the scheduler; jobs execute only for a trusted vault (`admin trust_vault`, hash-pinned); note how to opt out (omit the flag / run without the spoke) and that a bare local `a2kay serve` still needs the flag (a2kit follow-up)

## Prove (integration test)

- [x] `tests/test_serve_runs_jobs_e2e.py`: run the real `runtime.serve_services[0]` with a real a2kit `ServeContext(internal_uds=…)` over a TRUSTED tmp vault; drop a job with `triggers: ["project.created"]`; `entity.create` a project; poll (bounded) the entity read for the job's marker; assert it fired; cancel the service task
- [x] Same harness, UNTRUSTED vault: assert the scheduler runs but the job never executes (no marker) and no exception tears down the service

## Backlog / follow-up

- [x] Log the a2kit follow-up: an app-declared default `internal_uds` (or `serve_services`-needs-spoke) affordance so a bare `a2kay serve` runs the app's jobs flag-free

## Verify

- [x] `openspec validate --strict serve-runs-jobs` passes
- [x] `make check` green whole-tree (no carve-outs); the new e2e passes reliably
- [x] Real-vault read-only smoke stays green
