## Context

The July pass condensed whole K folders into a few entities each (a research became the research, its claims, its decisions and two or three artifacts), through MCP verbs, without the manifest. So a K file maps to a vault entity in three ways: exactly (an entity's `k_source` names the file), by folder (the folder was read whole and condensed), or not at all. Measured 2026-10-02 against K's tree at `3a087dffc` (2026-07-15, the commit that recorded what the July pass read).

## Decisions

**D1. Coverage is decided per K file from `k_source` and the baseline tree, never by fuzzy matching at classify time.** Name matching happens once, in `link-sources`, with a report; after that the classifier reads only `k_source` values. A folder link means "this folder was read at the baseline": its files present and unchanged at the baseline are `covered`, changed ones `edited`, absent ones `added`.

Known gap: the July Projects pass was shallow — ~499 decision, signal, synthesis and deliverable files sit in linked project folders, unchanged, and were never migrated. The classifier reports them `covered`. The Projects track resolves them per project; this change does not.

**D2. Only containers are linked.** Claims, sources and decisions condensed from a folder need no `k_source`: they are never proposed again, because their folder is linked. That brings the backfill from 1,026 entities to the 296 matched containers; edited files (~151) are resolved when their tranche is prepared.

**D3. `link-sources` writes through `entity.update` inside one write batch.** It bumps `updated:` on each stamped entity, which is true — the entity changed. The other path, direct frontmatter writes, needs a second import-linter exception for a one-shot. `extra` is sent merged with what is stored, so other provenance keys stay. A `k_source` that names nothing in K (77 entities carry `/`) is overwritten.

**D4. Exclusion is a path decision, made before a file is opened.** A gitignore-style pattern file passed as `--exclude`, kept outside the repo (it names real folders). Built in: dot-folders, `node_modules`, `site-packages`, `__pycache__`. Excluded files are counted, never read.

**D5. Prep writes skeletons; judgment stays in the manifest.** Default kind per place:

| K path | kind | parent |
|---|---|---|
| `Researches/<f>/readme.md` (any case) | research | — |
| `Researches/<f>/**/*.md` | artifact | the folder's research |
| `Inbox/*.md` | capture | — |
| `Calls/**/*.md` | call | — |
| `Journals/**/*.md` | journal | — |
| `Notes/**`, `Processes/**` | artifact (root) | — |

A research's `claims.yaml` (K's claim ledger, ADR 0043) becomes one claim per row: status `active` → `supported`, `contested` → `contested`, `superseded` → `retired`; confidence and the ledger's bookkeeping under `extra.k_claim` (confidence is not a field, ADR 0043 rule 4); sources and log in the body; `depends_on`, `contradicts`, `superseded_by` as relations between rows. A research's title drops the source's `R165:` numbering (the vault mints its own, and the store names a numbered kind's folder from its title); a placeholder or missing title falls back to the folder's name, since a readme's first heading is a section, not a name.

An inbox file's status the capture enum lacks is mapped (original kept under `extra.k_frontmatter`): `incubated` → `parked`; `resolved`, `researched`, `consolidated` → `triaged` (not `absorbed`, which requires the entity it became); `failed`, `archived` → `dropped`; anything else → `new`.

Body links (D8): a link naming a linked source points at its entity; a vault `type/id` link stays; a link to another file of the same run is written as a placeholder `⟦k:<source path>|name⟧` (not wikilink syntax, so the write gate does not refuse it) and the writer swaps it for `[[type/id|name]]` once every entry exists, reading the stored body so a resumed run finishes it too; any other becomes code text, because the write gate refuses a broken link. Links to agent memory files (`project_…`, `feedback_…`) fall in the last group (runbook I6).

Frontmatter fields the kind declares, and whose value it accepts (not a link, inside its enum), are kept; the rest go under `extra.k_frontmatter`, so nothing is lost and nothing undeclared is written. Title: frontmatter `title`, else the first `# ` heading, else the file name. Files prep cannot map (`claims.yaml`, data, code) are listed in the prep report as left in K for the AI pass to decide. A file whose frontmatter does not parse (107 in K) keeps it in the body and is listed. Prep sits in `cli/` beside the writer: it parses source markdown, and the file-format contract keeps markdown parsing out of `services`.

**D6. Parent by source path.** `parent_source` names another entry's `source_path` (or a linked K folder). The writer creates entries parents-first and passes the resolved URI as `parent`. A `parent_source` that resolves to nothing fails validation, before any write.

**D7. One attachment per entry, on create.** `attachment` is a path relative to the manifest's `source_root`; the writer passes it to `entity.create(file_path=…)`. On update it is not re-sent: the attachment manifest already holds its hash, and a changed PDF is a new entry. PDFs only per Alex (2026-10-01); validation refuses any other type.

## Risks

- Name collisions in `link-sources` (K reused prefixes: `052`, `103`, `140`, `146`) → the candidate with the vault folder's own number wins (P079 vs P160, the one tie on the real vault); otherwise reported as ambiguous, left unlinked, listed for a hand decision.
- The baseline overstates `covered` for files written 07-09..07-14 that the pass never saw (D1 gap). Reports say so.
