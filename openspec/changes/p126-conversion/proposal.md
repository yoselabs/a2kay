## Why

P126 (RU AI venture) is the next self-typed K project: 849 markdown files declaring their own `kind:` — 220 findings, 286 wave reports, board files, registers, a few hypotheses, decisions and opportunities. The July pass already made 47 of its sources into vault entities (the project, research notes, plans, registers, risks, the observation log), 36 of which K has edited since. Alex, 2026-10-03: "push, then P126".

## What Changes

- A P126 mapping table for `a2kay-migrate prep-typed --corpus p126`: finding → signal, hypothesis → claim, opportunity → option, decision → decision, waves and every other document → artifact.
- `prep-typed` skips a source the vault already holds (any `k_source`, including a fanned-out one) and lists it in the report as already in the vault; the readme of a project the vault holds is not drafted again, and the folder's entries hang under that project.
- A source field can be written into the body as a section (a finding's `evidence` quotes and `conditions`), so what a v2 field cannot hold is readable, not only kept in `extra.k_frontmatter`.
- A field rename names a fallback: the first source field present wins (`observed`, else `created`, becomes a signal's `date`).
- `skip_folders` matches any folder segment by glob (`*-raw` for P126's raw wave dumps), not only the top one.

## Capabilities

### Modified Capabilities
- `migration-delta`: prep for a self-typed corpus the vault partly holds.

## Impact

`src/a2kay/cli/migration_typed.py`, `cli/delta.py`, `cli/migrate.py`. No engine or kind change.
