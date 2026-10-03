## Why

Measured 2026-10-03: of 2,052 markdown files the delta calls `covered` (under a folder July read whole), 1,879 have under half their text anywhere in the vault — about 2.7M words. July wrote one summary entity per person, company, project and research, and stored the folder's readme and documents nowhere. The `covered` state assumed the folder was migrated whole; it was not. New project folders (unlinked `Projects/<n>-…`) get no default kind at all, so prep leaves them in K. Alex, 2026-10-03: "the whole purpose of this session - proper, comprehensive migration".

## What Changes

- `a2kay-migrate fill-bodies --source <K> --report <file> [--exclude <file>] [--apply]`: for each entity made from one K file, or from a folder whose readme it stands for, whose body holds under half of that file's text lines: the body becomes the vault body followed by K's body (links translated), K's frontmatter is kept in `extra.k_frontmatter` when absent, and the K version is stamped (`k_blob` + `source_hash`, or `k_readme_blob`), so `carry-edits` merges later K edits from it.
- `prep --state covered` takes covered files no entity names.
- Under a held project folder, a file declaring kind `decision`/`adr`, or in a `decisions/` folder, becomes a `decision`; one declaring `signal`, or in a `signal(s)/` folder, becomes a `signal` when a date is found, else an artifact (reported). Everything else stays an artifact.
- An unlinked project folder: its readme becomes a `project`, its other documents artifacts of it.
- `prep --state covered` reports, and does not draft, a file whose text lines the vault already holds (half or more, in any file).
- A journal page with no date anywhere becomes an artifact (reported); an empty one stays in K.
- `fill-bodies` appends only the K sections the vault body does not hold, and skips registers (their rows are items already).

- Fix: the vault frontmatter writer (`core/frontmatter_io`) and the manifest writer wrapped long plain scalars; a line break folded into one space, so a value holding two spaces in a row read back changed (a K path with double spaces named no file). Such a string is now written double-quoted; the manifest never wraps.

## Capabilities

### Modified Capabilities
- `migration-delta`: full K text into summary entities; covered files prepared; project folders placed.

## Impact

`cli/migration_carry.py`, `cli/migration_prep.py`, `cli/delta.py`, `cli/migrate.py`, `services/migration/manifest.py`, `core/frontmatter_io.py` (string representation only). No kind change.
