## Why

84 K files the July pass read have been edited in K since (bead a2kay-lgl.6). For 31 of them one vault entity names the file in `k_source`, and July hand-edited those bodies after writing them (links turned into vault links, a `Related:` line, rephrased references). Replacing the body with K's current text would undo that work; leaving it loses K's edits. Alex, 2026-10-03: "fix a2kay-lgl.6".

## What Changes

- `a2kay-migrate carry-edits --source <K> --baseline <rev> --report <file> [--exclude <file>] [--apply]`: for each K file edited since the version the vault last took in, three-way merges K's change into the entity's body — base: that version (`extra.k_blob`, else the baseline commit), theirs: K's current text, ours: the vault body. A clean merge updates the body and stamps `extra.source_hash` and `extra.k_blob`; a conflict is reported and nothing is written.
- Links are translated on base and theirs alike before the merge, so only lines K changed carry new link text.
- `a2kay-migrate prep --state edited` writes the edited files no entity names — under a folder July read whole and never migrated — as artifacts of that folder's entity.
- The report lists: carried, already carried, conflicts, a K frontmatter change (not applied), sources several entities hold (by hand), and edited files no entity names.

## Capabilities

### Modified Capabilities
- `migration-delta`: K edits carried into the entities made from them.

## Impact

`src/a2kay/services/migration/carry.py` (new), `cli/delta.py`, `cli/migrate.py`. No engine or kind change.
