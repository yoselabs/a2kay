## Context

a2kay v0.1 builds on `a2kit` (Apache 2.0, sole-author Robin). R136 settled the substrate decision; ADRs 0001–0013 lock the design surface; 5 spikes (S1–S5) and 4 validation passes (V1–V4) cross-confirmed the architecture. This change implements the **data plane** — the foundation that SearchRouter, SkillsRouter, and remote-MCP auth all depend on. Build target is `~/Workspaces/a2kay` (a fresh Python repo using a2kit as a library).

Key constraints carried in:
- **Files canonical, vault openable in Obsidian** — every entity is one .md file (ADR 0012)
- **`file_pattern` is HARD** — files outside their pattern are orphan errors; structural moves go through a2kay (ADR 0012 D2)
- **Warn-default validation** — only YAML parse error blocks writes; everything else is warn-and-record (ADR 0008)
- **Pending references are first-class** — broken `[[links]]` are objects, not errors (ADR 0006)
- **CLI = MCP peer** — every verb on both surfaces, same dispatch (ADR 0010)
- **Audit on every write** — append-only DuckDB log (ADR 0011)
- **Vault is portable** — user-evolved config in `.a2kay/`; derived data + secrets outside the vault (ADR 0014/0017)
- **Concurrency is opt-in optimistic** — content-hash `if_version`, retry-then-conflict-file (ADR 0020)
- **Conversion is opinionated** — per-format dispatch in code, all engines hard deps (ADR 0021)

## Goals / Non-Goals

**Goals:**
- Stand up the a2kit App skeleton with FastMCP serve + CLI dispatch + connections-as-instance
- Ship 3 routers (Ontology, Entity, Graph) + 1 admin slice + ValidationService + AuditMiddleware + conversion-engine seam
- Bootstrap a working ontology that matches Robin's existing Kay structure so the App can read his vault on day one
- Single shared `file_pattern` resolver library — never duplicated per surface (ADR 0012 D8)
- DuckDB sidecar for both graph index and audit log
- Be feature-complete for "Robin writes notes via CLI + Claude Code, reads via MCP, validates the vault graph" workflow

**Non-Goals:**
- Search (SearchRouter + qmd sidecar) — separate change
- Skills publishing (SkillsRouter) — separate change
- Profile-as-system-prompt-seed middleware — separate change (it's a router-orthogonal concern)
- Remote MCP / OAuth-DCR — blocked on a2kit DCR; separate change
- Auto-node creation from prose (NER) — v0.2+ per ADR 0009 (but the 3 schema hedges ship in this change's graph index)
- Multi-instance auth federation; cross-instance queries — out of scope
- UI — backlog v1/v2
- Migration tooling for schema evolution — v0.2 per ADR 0008

## Decisions

### Graph & audit sidecar = DuckDB (not SQLite)

Two sidecar databases per a2kay instance: `graph.duckdb` and `audit.duckdb`, both under `$A2KIT_CONFIG_HOME/a2kay/<instance>/`.

DuckDB chosen because:
- Analytical queries dominate (`graph.validate_vault` aggregates across kinds; `audit.audit_log` filters by verb/principal/time)
- Columnar storage compresses well at vault scale (1.5k–10k entities)
- Single-file embedded; no daemon
- Parquet-friendly for future export

SQLite considered: simpler, more ubiquitous, but row-store hurts the aggregation queries that dominate this workload. The simplicity benefit doesn't outweigh the analytical-query gap.

### File-pattern resolver as a library (D8)

`a2kay.core.file_pattern` is a pure-function library — input: `(kind_schema, parent_id?, slug?)`, output: resolved path. Called by:
- `EntityRouter.create / move`
- `GraphRouter.validate_vault`
- File-watcher reconcile loop
- (Future) Obsidian companion plugin

One implementation. Drift between surfaces is impossible by construction (Hugo issue #8935 lesson from V4).

### ValidationService is DI-provided

`a2kit.App.provide(ValidationService)` — one instance per App. `EntityRouter` and `GraphRouter` both receive the same instance. No router can fork a private validator. This is the structural defense against the validation-drift concern that motivated ADR 0006.

### Conversion is opinionated per-format dispatch (ADR 0021, R142)

Engine choice per format is encoded in `conversion/dispatch.py` (`select_engine` + `fallback_chain_for`) — NOT a user-facing `conversion.yml`. R142 found clear per-format winners under local-first + Apache/MIT-preferred constraints: pdf→docling, docx→pandoc `--track-changes=all`, pptx→markitdown + python-pptx notes pass, xlsx→markitdown, html→trafilatura, legacy `.doc/.ppt/.xls`→LibreOffice headless normalize then re-dispatch. Each format has a fallback chain. All default-path engines are HARD dependencies (no optional extras in v0.1 — a2kay is opinionated and works out of the box; footprint optimization is deferred). AGPL (`pymupdf4llm`) and GPL (`marker`) engines stay OUT of the default chain on license grounds (P125 public release), not footprint. `conversion/fidelity.py` grades output (length ratio + retained-structure counts + encoding-garbage density) → `high|partial|failed`. No `entity.reconvert` verb; reconversion is a future migration script.

### Vault layout: portable `.a2kay/` + derived-data split (ADR 0014, 0017)

User-evolved config travels with the vault. A `.a2kay/` directory at the vault root holds `ontology/`, `templates/`, `skills/`, `jobs/`, and `prompt.md` — so cloning or syncing the vault to a new device carries the same ontology, templates, skills, jobs, and discovery pitch. Derived + machine-local data (`registry.yml`, `graph.duckdb`, `activity.duckdb`, conversion cache, provider tokens) live under `$A2KIT_CONFIG_HOME/a2kay/` and never enter git — they are reconstructable from the vault (graph) or are machine-local secrets (tokens). Bootstrap installs into `.a2kay/`, not the config home. `.gitignore` + `.gitattributes` are written into a fresh vault so it is git-ready; v0.1 is bring-your-own-git (no git commands run — git as sync/history is the user's, with verbs deferred to v0.2).

### Optimistic concurrency: content-hash if_version (ADR 0020)

Multi-surface editing (claude.ai writes while Obsidian saves) needs a safety net. Every `entity.read` returns a `version` = SHA-256 over the *canonicalized* file (frontmatter keys sorted, LF, single trailing newline). Writes (`update`/`move`/`delete`/`convert`) take an optional `if_version`; when supplied, the system recomputes the hash immediately before writing and proceeds only on match. On mismatch it retries the merge twice (re-reading each time); if still stale it writes the caller's intended content to `<base>.conflict.<iso8601>.<who>.md` and returns `version_conflict` — the canonical file is never silently overwritten. `force=true` opts back into last-write-wins. SHA-256 (stdlib `hashlib`) chosen over xxhash64 for collision-resistance and zero extra dependency; canonicalization is the load-bearing part (same bytes → same token everywhere).

### Surfaces + reconciler (ADR 0022)

`entity.upload` is dual-mode: inline `file` bytes (the claude.ai / remote-MCP path) XOR a local `path` the server reads directly (the claude-code / CLI path) — both supplied or neither is an `input` error; path mode copies (never moves) the original. `entity.next_id(kind)` pre-allocates the next free id (max numeric + 1, zero-padded to the pattern's width) so forms and callers don't race. `admin.reconcile` reconciles outside edits (Obsidian): created/modified/deleted files are re-indexed; `file_pattern` violations are reported as `orphan` and NEVER silently auto-moved. Activity entries are tagged with the originating `surface` (claude.ai / claude-code / cursor / cli) from transport context, recorded as `unknown` when the transport id is not exposed (a2kit ask A2).

### Profile: kernel + distilled overlay (ADR 0016)

`Profile/me.md` is the human-authored identity kernel — canonical, never silently machine-mutated. `Profile/me.distilled.md` is a reserved companion overlay for an agent-regenerated distillation (backlinks + recent activity). v0.1 ships only the file shape; the regen job is Phase 2. The graph indexer skips any `*.distilled.md` so the overlay never pollutes the graph or counts as an entity.

### Form-friendly ontology fields

`FieldSpec` gains optional `description` + `widget_hint`, and `KindSchema` gains optional `display_priority`. These are descriptive metadata the deferred UI uses to render entity-edit forms without a later schema migration. They do not affect v0.1 validation or storage; they round-trip through `ontology.describe`.

### Append-only audit via middleware

`AuditMiddleware` wraps the a2kit dispatcher. One entry per verb invocation. Append-only is application-level contract — operator-root can still tamper, but that's a Scenario A vs B concern deferred to v1.2+ (cryptographic isolation).

### Bootstrap ontology lives in the repo

`a2kay/bootstrap/ontology/*.yml` — the 10 foundational kinds (note, project, research, adr, scoping_doc, timeline, raw_signal, artifact, person, profile) ship with the package. On first run against a vault, the bootstrap is installed into `.a2kay/ontology/` + `.a2kay/templates/` at the vault root (NOT the config home — ADR 0014, so it travels with the vault). Users can subsequently edit, add, or override via MCP/CLI.

This means a freshly installed a2kay can read Robin's existing Kay vault on day one without any onboarding wizard.

### Frontmatter library: `python-frontmatter`

Lightweight, well-maintained, preserves comments + key order via `ruamel.yaml` backend. Tested against ADR 0012's "Obsidian edits stay safe" contract. Atomic writes via `tempfile.NamedTemporaryFile` + `os.replace` for crash safety.

## Risks / Trade-offs

- **[Risk]** DuckDB schema evolution as the graph index grows new edge types in v0.2+ (NER `extracted`/`proposed` per ADR 0009). → **Mitigation:** schema-version field on graph.duckdb + migration script per minor version; v0.1 already reserves the columns.
- **[Risk]** Hard-enforced `file_pattern` will trip Robin if Obsidian-side file moves happen (drag-and-drop). → **Mitigation:** File watcher detects pattern violations, marks files as `orphan`, surfaces in `admin.reconcile`. Never silent auto-move (Logseq lesson V1).
- **[Risk]** Conversion-engine default pick is empirical and could land on a poor choice. → **Mitigation:** `conversion.fidelity` ensures users see lossiness; engine swap is a single config change; seam is preserved.
- **[Risk]** AuditMiddleware adds latency to every dispatch. → **Mitigation:** Append to in-memory queue + periodic flush; ~100µs per write at expected vault scale. Measure during impl.
- **[Risk]** Bootstrap ontology assumes Robin's current Kay layout; Morgan's vault will need a different bootstrap. → **Mitigation:** Bootstrap is a YAML pack, not hardcoded; multiple bootstrap profiles supported (`--bootstrap=personal-kay` vs `--bootstrap=presale`).
- **[Risk]** Anytype-style "users want cascading required-relation migrations" requests will arrive eventually (V1 community thread #8757). → **Mitigation:** v0.1 ships the warn-shape only; migration tooling is v0.2 work; the file+frontmatter substrate makes it cheap to add later.

## Migration Plan

This is the first a2kay change — no existing system to migrate from. Two practical concerns:

1. **Existing Kay vault** (`~/Documents/Knowledge/`) becomes `kay-demo`'s vault root. Non-destructive — first read pass discovers entities, validates against bootstrap ontology, surfaces violations (most existing Calls / Journals lack frontmatter — lazy tolerance per ADR 0004). Robin decides per-file whether to backfill or leave.
2. **Two-instance bring-up**: deploy `kay-demo` against `~/Documents/Knowledge/`; later, configure `kay-alt` against her vault path. Both use the same binary, distinct config + storage.

**Rollback strategy:** Since the vault is files-canonical, "rolling back a2kay" = stopping the daemon. The vault is untouched markdown. Audit log + graph sidecar can be deleted; both are derived (audit is the one exception, but it only records what happened — its loss is logging loss, not data loss).

This is the S5 north-star defense: exit cost = `kill a2kay`. Never higher.

## Open Questions

1. **Conversion engine default**: RESOLVED by R142 / ADR 0021 — opinionated per-format dispatch (pdf→docling, docx→pandoc, pptx/xlsx→markitdown, html→trafilatura, legacy→LibreOffice), all engines hard deps, no bake-off needed.
2. **Audit log retention**: forever (default) vs rotate-after-N (size or time). Default forever; tune if disk pressure ever surfaces.
3. **`graph.walk` semantics for cycles**: terminate on revisit, return path? Or unique-node bounded BFS? Lean unique-node BFS for v0.1.
4. **Reconcile MCP shape**: CLI handles interactive trivially; MCP path needs a two-call "preview" then "apply" flow. Design during impl.
5. **Atomic-rename on cross-filesystem moves**: `os.replace` semantics differ; if `entity.move` ever crosses devices, fallback to copy+delete with audit-log marker. Document during impl.
