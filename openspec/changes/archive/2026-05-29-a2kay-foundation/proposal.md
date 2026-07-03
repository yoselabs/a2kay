## Why

Kay (Robin's daily-driver knowledge base at `~/Documents/Knowledge/`) cannot be reached from claude.ai mobile or desktop, has no ontology enforcement, and no graph validation — it drifts silently as it grows. Rebuilding Kay as an `a2kit`-native MCP application (P136 a2kay) makes the vault remotely accessible, schema-validated, and multi-instance — unblocking Robin daily use from claude.ai, Morgan's onboarding to her own a2kay, and design-partner colleagues asking for their own instances. R136 settled the substrate decision (a2kit-native; doobidoo + OpenViking rejected); 22 ADRs lock the design surface (0014–0022 added 2026-05-29, each backed by multilingual research R139–R144). This change builds the **data-plane foundation** that everything else (search, skills, profile) depends on.

## What Changes

- **NEW** a2kit App scaffold for a2kay — `app = a2kit.App("a2kay")` with FastMCP serve, CLI dispatch, connections-as-instance (multi-deployment via `kay-demo`, `kay-alt`)
- **NEW** OntologyRouter — register/update/list/describe/delete/validate entity kinds with schema + template + `file_pattern` (hard-enforced) + `required_relations` + `allowed_relations` + `on_create_emit` + `validation_overrides`
- **NEW** EntityRouter — generic CRUD by `(kind, id)`: read/list/exists/create/update/delete/move/convert/upload/download with attachment pattern (stub .md + binary in raw/ or artifacts/)
- **NEW** GraphRouter — read-only graph queries: backlinks/broken_refs/validate_vault/contained_in/contains/walk over a DuckDB sidecar
- **NEW** ValidationService — `provide()`-injected; warn-default policy, per-kind opt-in to block, pending-refs model (broken `[[links]]` are first-class objects, not errors)
- **NEW** File-pattern resolver as a single shared library called by write path, validate path, watcher, and any future Obsidian companion (no duplicated implementations — ADR 0012 D8)
- **NEW** AuditMiddleware — append-only DuckDB audit log per instance (`who`/`what`/`when`/`result`/`latency_ms`/`trace_id`); bodies excluded by default; CLI-only read surface
- **NEW** Conversion-engine seam — `ConversionEngine` interface for markitdown/docling/unstructured plug-in; ship one default; record `conversion.fidelity` per ADR 0012 D7
- **NEW** CLI parity for every router verb — first-class peer to MCP (ADR 0010); same a2kit dispatch path; page-tsv/TSV/JSON output switchable
- **NEW** Bootstrap ontology — register foundational kinds: `note`, `project`, `research`, `adr`, `scoping_doc`, `timeline`, `raw_signal`, `artifact`, `person`, `profile` — schemas + templates + file_patterns matching Robin's existing Kay layout
- **NEW** Portable vault layout (ADR 0014) — all user-evolved config (`ontology/`, `templates/`, `skills/`, `jobs/`, `prompt.md`) lives in `.a2kay/` at the vault root so it travels with a clone/sync; derived data + secrets (`registry.yml`, `*.duckdb`, conversion cache, tokens) live under `$A2KIT_CONFIG_HOME/a2kay/` and never enter git
- **NEW** Git bootstrap files (ADR 0017) — `.gitignore` + `.gitattributes` written into a fresh vault so it is git-ready; v0.1 is bring-your-own-git (no git commands run)
- **NEW** Optimistic concurrency (ADR 0020) — content-hash `version` token on read; opt-in `if_version` precondition on update/move/delete/convert; retry-twice-then-`<base>.conflict.<iso>.<who>.md`; `force` escape. Canonical file is never silently lost when claude.ai and Obsidian race.
- **NEW** Opinionated conversion dispatch (ADR 0021) — engine choice per format is encoded in `conversion/dispatch.py` (no `conversion.yml`): pdf→docling, docx→pandoc, pptx/xlsx→markitdown, html→trafilatura, legacy→LibreOffice. All engines are hard deps (no optional extras in v0.1); AGPL/GPL engines excluded on license grounds. No `entity.reconvert` verb.
- **NEW** Surfaces + reconciler (ADR 0022) — dual-mode `entity.upload` (inline `file` bytes XOR local `path`), `entity.next_id` allocation, `admin.reconcile` for outside (Obsidian) edits with orphan reporting (never silent auto-move), and surface-tagged activity
- **NEW** Form-friendly ontology fields — optional `FieldSpec.description`/`widget_hint` + `KindSchema.display_priority` so the deferred UI can render entity forms without a schema migration (descriptive only; no v0.1 validation impact)
- **DEFER** SearchRouter (qmd sidecar wiring) → separate change
- **DEFER** SkillsRouter, Profile-as-system-prompt-seed loading middleware → separate change
- **DEFER** Auth (OAuth-DCR per KB) → blocked on a2kit DCR landing; this change ships with env-var bearer for CLI + Robin-only local mode

## Capabilities

### New Capabilities
- `ontology-engine`: Register, validate, and evolve entity kinds with schema + template + file_pattern + relations + on-create-emit + validation overrides. The runtime primitive that lets a2kay (and users via MCP) define new entity classes.
- `entity-crud`: Generic create/read/update/delete/move/list/exists/convert over any registered kind. The single write path into the vault; enforces file_pattern; handles attachments via stub .md + binary pattern; emits audit log on every write.
- `graph-index`: DuckDB-sidecar derived graph index over the vault. Edges carry `origin` discriminator, `source_span`, `confidence`. Backlinks, broken_refs, walk, contained_in, validate_vault. Read-only graph queries.
- `validation-service`: DI-injected ValidationService with warn-default + per-kind opt-in policy; pending-refs model; required-field/type-coerce/broken-ref/required-relation/schema-drift checks; shared by EntityRouter and GraphRouter.
- `attachment-pipeline`: Upload binary → store under `raw/` or `artifacts/` → opinionated per-format conversion (ADR 0021, R142 dispatch table) → emit stub .md with `attachment_role` + `conversion.fidelity` frontmatter. Engine choice is code-level, not configurable.
- `audit-log`: Append-only DuckDB audit log per a2kay instance, recording every router invocation (verb, principal, args-redacted, result, latency, trace_id). CLI-only read surface; bodies excluded by default.
- `bootstrap-ontology`: Initial set of registered kinds matching Robin's existing Kay structure: `note`, `project`, `research`, `adr`, `scoping_doc`, `timeline`, `raw_signal`, `artifact`, `person`, `profile`. Templates + file_patterns + relations declared. Profile is a singleton kernel (`Profile/me.md`) with a reserved indexer-skipped distilled overlay (`Profile/me.distilled.md`).
- `vault-layout`: Portable `.a2kay/` config tree at the vault root (ontology/templates/skills/jobs/prompt.md) + derived-data/secrets split under `$A2KIT_CONFIG_HOME/a2kay/` + git bootstrap files. Clone the vault, keep your ontology; delete the sidecars, rebuild from files.
- `optimistic-concurrency`: Content-hash `version` token + opt-in `if_version` precondition on writes + retry-then-conflict-file resolution + `force` escape. The safety net for multi-surface concurrent edits (claude.ai vs Obsidian).
- `surface-reconciler`: Dual-mode upload (bytes XOR path), `entity.next_id`, `admin.reconcile` for outside edits (created/modified/deleted/orphan, never silent auto-move), and surface-tagged activity.

### Modified Capabilities
<!-- None — this is the first a2kay change; no existing capabilities. -->

## Impact

- **Code**: New repo `~/Workspaces/a2kay` (already initialized). New a2kit App; six routers (only three in this change); ValidationService; AuditMiddleware; file_pattern resolver lib; conversion-engine seam; bootstrap ontology YAML files; CLI + MCP serve.
- **Dependencies**: `a2kit` (Apache 2.0, sole-author Robin — substrate); `duckdb` (graph + audit/activity sidecars); `pydantic` (schemas); `ruamel.yaml` + `python-frontmatter` (round-trip frontmatter); `rapidfuzz` (broken-ref suggestions); `hashlib`/SHA-256 (content-hash version tokens, stdlib — `xxhash` rejected). Conversion engines are ALL hard deps (opinionated, ADR 0021): `docling`, `pandoc` (via `pypandoc` or system binary), `markitdown`, `python-pptx`, `trafilatura`, `readability-lxml`, `html2text`, `openpyxl`; LibreOffice headless for legacy formats (system binary). AGPL/GPL engines (`pymupdf4llm`, `marker`) excluded on license grounds.
- **Infrastructure**: Two deployments envisioned (`kay-demo`, `kay-alt`) on Robin's homelab via Dokploy + Traefik + Tailscale (per [[deployment-platform]]). One Docker compose unit per a2kay instance. Not deployed in this change — local-dev only.
- **External (claude.ai)**: Not yet reachable from claude.ai mobile in this change — OAuth-DCR + remote MCP land in a separate change once a2kit DCR ships.
- **Existing Kay vault**: Not touched. a2kay points at `~/Documents/Knowledge/` as `kay-demo`'s vault root; reads are non-destructive; writes go through `entity.create`/`entity.update` which respect `file_pattern`. Lazy tolerance for un-frontmattered existing Calls/Journals (ADR 0004).
- **APIs**: 23 MCP-visible verbs (Ontology 6 + Entity 11 incl. `next_id` + Graph 6) + 8 CLI-only (Admin) in this change. `if_version`/`force` are optional params on the four write verbs. Other 8 verbs (Search 4 + Skills 4) land in their own changes.
- **Reference Project**: ~/Documents/Knowledge/Projects/136-a2kay/ — full ADR set (0001–0022; 0014–0022 added 2026-05-29 from R139–R144), spike findings (S1–S5), validation reports (V1–V4), router catalog. This change implements the data-plane subset.
