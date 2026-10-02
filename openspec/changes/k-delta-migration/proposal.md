## Why

K freezes and a2kay becomes the only knowledge base. About 4,900 K files are not in the vault: new folders (34 researches, every call, inbox note, journal), files added inside folders migrated in July, and ~151 files edited after migration. The bulk pass ran through agents calling the MCP verbs, so only 229 of 1,255 vault entities record the K file they came from (`extra.k_source`). Without that, no tool can tell which K files are already in the vault, and a second import would duplicate them. The manifest writer also cannot carry a PDF or nest an entity under one it creates in the same run.

Order (Alex, 2026-10-02): new researches first, then Inbox and Calls. P160 and P126 (2,149 of the added files) have their own structure and get their own changes.

## What Changes

- **Link sources:** `a2kay-migrate link-sources` stamps `extra.k_source` on each project, research, person and company that lacks one, naming its K folder or file, matched by name with the numeric prefix stripped. Exactly one match or it is reported, never guessed. Dry run unless `--apply`; one commit.
- **Delta report:** `a2kay-migrate delta` sorts every in-scope K file into one state: `excluded`, `migrated`, `covered`, `edited`, `added`, `unlinked`, comparing against K's git tree at a baseline commit (the K state the July pass read). Exclusions are decided by path before any file is opened; the exclusion list is a file outside the repo.
- **Delta manifest:** `a2kay-migrate prep` writes manifest entries for the `unlinked` files of chosen folders, with a default kind per folder (research and its documents, capture, call, journal, artifact). The entries are the skeleton an AI pass then edits; nothing is written to the vault by this step.
- **Writer:** an entry may name its parent by source path (`parent_source`), so a research and its documents are created in one run, parents first; and may carry one PDF (`attachment`), uploaded as the created entity's attachment.

## Capabilities

### New Capabilities
- `migration-delta`: link sources, classify K files against the vault, build delta manifest entries.

### Modified Capabilities
- `migration-writer`: parent by source path; one attachment per entry.

## Impact

`src/a2kay/services/migration/` (new `delta.py`, `link_sources.py`, `source_scope.py`; `manifest.py` entry fields), `src/a2kay/cli/` (new `delta.py`, `migration_prep.py`; `migrate.py`, `migration_writer.py`). No engine or kind change. Bead a2kay-lgl.
