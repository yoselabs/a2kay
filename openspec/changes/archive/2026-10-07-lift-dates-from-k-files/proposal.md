## Why

The first `dates` run (vault 8376584c) made dates worse. It read K's `created` only from
`extra.k_frontmatter`, but the July migration had already moved a parseable `created` out of
there into the entity's own `created`. So the lift fell back to the K add commit, and for 485
entities wrote a bulk commit's date (one commit added 3,269 files) over the real one.
Measured in the 2026-10-07 dates review (`~/Documents/Drop/a2kay-review-dates-reads/review.md`).

The same review found dates the step never filled: 12 calls with no `recorded_at` (the date is
in the id), 45 captures from ignored `Untitled N.md` files with no history, and 132 entities
whose `created` is later than their `updated`.

## What Changes

- `dates` reads K values from the K file's own frontmatter first, then `extra.k_frontmatter`.
- A capture whose `arrived_at` is its K add commit's day takes an earlier K `created`/`date`.
- A capture with no K history takes its K file's birth time on disk.
- A call with no `recorded_at` takes the date its id starts with (date only, no zone guessed).
- `created` is never written later than `updated`.
- The requirement text now says what the code has done since 2026-10-06: the earlier of the K
  add commit and the K date wins (it said the git date wins).

## Capabilities

### Modified Capabilities

- `migration-delta`: "Dates come out of extra and created from the K history".

## Impact

- Code: `services/migration/lift.py` (`_World.k_frontmatter`, `k_value`, `born`;
  `_created`, `_k_created`, `_arrival_before_floor`, `_domain_date`).
- Applied as vault commit 54eb0d2d (649 entities). No wire change.
