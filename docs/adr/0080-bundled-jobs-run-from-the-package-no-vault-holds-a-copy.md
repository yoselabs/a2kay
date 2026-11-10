---
id: 0080
title: Bundled jobs run from the a2kay package; jobs in a vault are opt-in
statement: Bundled jobs run from the installed package with no copy in the vault and no trust grant; a vault's own jobs are off unless the owner turns them on; jobs run on the interpreter the gate tests.
concerns: [job-runtime, packs]
status: accepted
decided_by: owner
updated: 2026-11-10
---

# 0080 — Bundled jobs run from the a2kay package; jobs in a vault are opt-in

The owner's call (2026-11-10), after three job-runtime bugs in one day: the knowledge base should
not carry code, and custom jobs are not what a2kay is trying to be right now.

## Decision

- **Bundled jobs run from the package.** `adopt-inbox`, `import-calls`, `match-evidence`,
  `project-attachment` and `write-call-minutes` are loaded from the installed a2kay,
  not from a copy in `.a2kay/jobs/`. A pull plus an install updates them; nothing is copied or
  re-trusted. Every other control stays: the kinds check (ADR 0037), the lease scopes, the daily
  attempt limits (ADR 0078), failure asks.
- **A vault's own jobs are off by default.** `.a2kay/jobs/*.py` runs only when the owner turns it on
  in the vault's settings (the setting's name is settled in the ticket). When on, it keeps today's
  trust: per vault plus a hash of the job set. Code the owner writes still lives in the vault if they
  want it there; a synced vault no longer runs code by default.
- **One interpreter.** The owner's install uses the Python in `.python-version`, the one the gate
  tests. Until 2026-11-10 the gate ran 3.12 and the Mac's tool ran Homebrew's 3.14.
- **Each ctx verb a bundled job calls has a spoke scenario.** Unit tests with a fake ctx do not see
  the real spoke, FastMCP or the subprocess.

## Why

- On 2026-11-10 `match-evidence` failed to load (3.14 `@dataclass` needs the module in `sys.modules`),
  re-triggered itself 16,991 times (its failure ask is an update, and it triggers on updates), and
  read search hits as dicts (FastMCP returns a dataclass for a verb with an output schema). All three
  were runtime defects the gate could not reach; linting the jobs would have caught none.
- The vault copy of a bundled job goes stale on every pull. In one day it was copied and the vault
  re-trusted five times; each untrusted gap stopped call import.
- A job is arbitrary Python with the owner's OS permissions (ADR 0042 item 9). A knowledge base that
  syncs should not be able to carry it.

## Rejected

- Keep the copies and add a sync step: the staleness and the re-trust come back, and the copy is the danger.
- Lint the vault's jobs: the bundled ones are already linted and were identical to their copies.
- Delete vault jobs outright: the owner's own agent-built tools (ADR 0042 tier T3) have no other home.

## Consequences

- A migration removes the copies from existing vaults and their trust records.
- `trust_vault` applies only to a vault's own jobs.

## History

- 2026-11-10: the list named `profile-regen`, which the package no longer ships (five bundled jobs); corrected.
- 2026-11-10: accepted by the owner ("ok", after the three bugs and this ADR were put to them).
- 2026-11-10: proposed. Trigger: the three bugs above, found while writing minutes for 405 calls.
  Amends ADR 0042 item 9 (code copied into `.a2kay/jobs/`) for bundled jobs.
