---
id: 0059
title: An update that only adds or removes set members needs no version
statement: update takes add/remove without version when they are its only arguments; they are commutative, so a conflict is impossible by construction.
concerns: [entity-crud]
status: proposed
decided_by: agent
updated: 2026-10-18
---

# 0059 — An update that only adds or removes set members needs no version

## Context

Linking evidence to about 20 entities (a2kay-6x01.3) cost a read each, or a dummy version and `force`, for a change
that cannot lose anyone's work: adding a member to a set and removing one are commutative and idempotent.

## Decision

1. `version` is optional on `update`. Without it the call may carry `ref`, `add` and `remove` and nothing else; any
   other argument (`fields`, `title`, `parent`, `body`, `edits`, `body_file`, `attach`) is refused `invalid_argument`
   with `details.argument` `version`.
2. The members change is applied to the file as it is at write time, under the store's single writer, so two
   concurrent set changes both land. Validation sees the current entity.
3. A `version` that is sent is still checked, stale or not: the agent that sends one asked for the guard.

## Rejected

- Optional `version` for every update: last-write-wins on a field is the conflict `version` exists to stop.
- A separate verb for set changes: the same `add`/`remove` already live on `update`, and one more tool costs the
  tool list's budget.

## History

- 2026-10-18: proposed (agent, a2kay-6x01.3); the owner decides whether it is accepted.
