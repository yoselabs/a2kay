## 1. Project scaffold

- [x] 1.1 Initialize Python project — `pyproject.toml` with `uv`, `ruff`, `ty` type checker, `pytest`
- [x] 1.2 Add dependencies: `a2kit`, `duckdb`, `pydantic`, `ruamel.yaml`, `python-frontmatter`, `httpx`, `typer`
- [x] 1.3 Create repo layout: `src/a2kay/{core,routers,services,bootstrap,conversion,cli}`
- [x] 1.4 Wire a2kit `App("a2kay")` skeleton + console-script entrypoint + Makefile (dev/test/lint targets)
- [x] 1.5 Wire CI minimal — lint + type check + tests on PR

## 2. Core libraries (shared by every router)

- [x] 2.1 `core/file_pattern.py` — pure function library: resolve `file_pattern` from kind schema + args; reverse-match path → (kind, id, slug, parent). Single source for write/validate/watcher paths (ADR 0012 D8)
- [x] 2.2 `core/frontmatter_io.py` — atomic read/write of `.md` with YAML frontmatter via `ruamel.yaml` (preserve comments + key order); tempfile + `os.replace` for crash safety
- [x] 2.3 `core/uri.py` — `kay://entity/<kind>/<id>` URI scheme parser + builder
- [x] 2.4 `core/typed_errors.py` — wire ADR 0004 typed errors via `a2effect`; `ValidationError`, `NotFoundError`, `CardinalityError`, etc.
- [x] 2.5 Unit tests for each core library — table-driven where applicable

## 3. ValidationService

- [x] 3.1 `services/validation.py` — `ValidationService` class with `validate_entity`, `validate_refs`, `resolve_pending`, `validate_vault`; `ValidationResult` / `Warning` / `BrokenRef` types
- [x] 3.2 Implement check engines: `required_field`, `type_coerce`, `broken_ref`, `required_relation`, `schema_drift`; per-kind override application
- [x] 3.3 Wire `provide(ValidationService)` on the a2kit App as singleton (DI assertion: both routers see same instance)
- [x] 3.4 Tests for each check + per-kind override behavior + ambiguous-ref-stays-pending case

## 4. Graph index (DuckDB sidecar)

- [x] 4.1 `services/graph_store.py` — DuckDB schema migration (v1): tables `node`, `edge` with columns per spec (`origin`, `source_span`, `confidence`, `edge_kind`, `target_name_text`)
- [x] 4.2 `services/graph_indexer.py` — vault scanner that parses frontmatter + body wikilinks → upserts nodes + edges; idempotent
- [x] 4.3 Pending-ref index: `target_name_text` populated for unresolved links; `resolve_pending` updates rows in transaction
- [x] 4.4 Tests: index a fixture vault, assert backlinks/contained_in/broken_refs match expected
- [x] 4.5 Indexer skips `*.distilled.md` overlays (ADR 0016) — never indexed as entities, their wikilinks make no edges; test asserts skip

## 5. Audit middleware

- [x] 5.1 `services/audit_store.py` — DuckDB schema v1: `audit_log` table with columns per spec (`ts`, `instance`, `principal`, `verb`, `args_redacted`, `result`, `latency_ms`, `trace_id`, `schema_version`)
- [x] 5.2 `core/audit_middleware.py` — `@audited` decorator on router verbs; emit one entry per invocation (MCP or CLI); body/binary redaction rules
- [ ] 5.3 In-memory queue + periodic flush; latency budget ≤100µs per write at expected scale — deferred (sync insert is fine at v0.1 scale; revisit if audit becomes a hot path)
- [x] 5.4 Tests: append-only at application level (executable forbidden-pattern check on sources); redaction for upload + profile_set

## 6. OntologyRouter

- [x] 6.1 `routers/ontology.py` — `register/update/list/describe/delete/validate_kind` verbs via a2kit `@read`/`@write`/`@list_`
- [x] 6.2 Schema persistence: write `$A2KIT_CONFIG_HOME/a2kay/<instance>/ontology/<kind>.yml`; reload on startup
- [x] 6.3 file_pattern collision detection; template existence check; cardinality enforcement (collisions + templates done; cardinality enforced at entity-create time in Group 10)
- [x] 6.4 `describe` is schema-derived (no separate description field); enforced by test
- [x] 6.5 Tests covering all spec scenarios for ontology-engine
- [x] 6.6 Form-friendly fields: `FieldSpec.description` + `widget_hint` (optional), `KindSchema.display_priority` (optional); descriptive only, returned by `describe`, no validation impact; tests for round-trip + missing-metadata tolerance

## 7. Bootstrap ontology pack

- [x] 7.1 Write 10 YAML kind files under `src/a2kay/bootstrap/ontology/`: `note`, `project`, `research`, `adr`, `scoping_doc`, `timeline`, `raw_signal`, `artifact`, `person`, `profile`
- [x] 7.2 Write 10 templates under `src/a2kay/bootstrap/templates/<kind>.md` (frontmatter skeleton + body placeholders)
- [x] 7.3 First-run hook: on instance init, install bootstrap into `.a2kay/ontology/` + `.a2kay/templates/` at the vault root if absent (ADR 0014 — portable, NOT config home)
- [x] 7.4 Tests: fresh init produces exactly 10 kinds; user override persists across restart
- [x] 7.5 Validate against Robin's existing Kay vault — bootstrap kinds should resolve correctly to existing files
- [x] 7.6 Profile kernel/distilled shape (ADR 0016): `profile` singleton at `Profile/me.md`; reserve `Profile/me.distilled.md` overlay path (regen is Phase 2); template documents the kernel/overlay split

## 8. Vault layout + portability (ADR 0014 / 0017)

- [x] 8.1 `core/layout.py` — resolve vault root, `.a2kay/` config tree (ontology/templates/skills/jobs/prompt.md), and `$A2KIT_CONFIG_HOME/a2kay/` derived-data root (registry.yml, graph.duckdb, activity.duckdb, cache, tokens). Single source for all path resolution.
- [x] 8.2 First-run scaffold: create `.a2kay/` subtree + `prompt.md` stub when absent; never overwrite a synced `.a2kay/`
- [x] 8.3 Derived/secret split: graph + activity + audit DuckDBs + conversion cache + provider tokens live under `$A2KIT_CONFIG_HOME/a2kay/`; never written into the vault
- [x] 8.4 Git bootstrap files: write `.gitignore` (ignore `*.duckdb`, cache) + `.gitattributes` (mark `raw/`/`artifacts/` binary) into a fresh vault; v0.1 runs NO git commands
- [x] 8.5 Tests: fresh vault gets `.a2kay/` + git files; cloned vault with populated `.a2kay/` re-registers kinds without re-bootstrap or overwrite; deleted graph.duckdb fully rebuilds via reindex

## 9. Optimistic concurrency (ADR 0020)

- [x] 9.1 `core/version.py` — canonicalize (frontmatter keys sorted, LF, single trailing newline) + SHA-256 over `frontmatter + body`; pure function, single source for every version computation
- [x] 9.2 `version` token returned on `entity.read`; stable across no-op reads
- [x] 9.3 `if_version` precondition helper: recompute-before-write, match-or-conflict; retry merge up to 2× re-reading each time; `force=true` bypasses
- [x] 9.4 Conflict-file writer: `<base>.conflict.<iso8601-utc>.<who>.md` with caller's intended content; return `version_conflict` typed error carrying `{conflict_path, expected, actual, who}`; canonical file untouched
- [x] 9.5 Tests: matching precondition writes + returns new version; stale precondition → retries then conflict file (canonical preserved); force bypasses (no conflict file); canonicalization stability (frontmatter key reorder → same token)

## 10. EntityRouter

- [x] 10.1 `routers/entity.py` — `read/list/exists/create/update/delete/move/convert/next_id` via a2kit verbs; all writes go through ValidationService + AuditMiddleware
- [x] 10.2 `create` calls `on_create_emit` companions (depth=1 cap); resolves pending refs to new entity on insert
- [x] 10.3 `read` returns `version` token; `update/move/delete/convert` accept optional `if_version` + `force`, enforced via `core/version.py` (Group 9)
- [x] 10.4 `move` updates referrer frontmatter atomically (transaction-like across files); cross-device fallback to copy+delete with audit marker
- [x] 10.5 `convert` checks `allowed_conversions` on source kind; moves file; updates frontmatter `kind` field
- [x] 10.6 `next_id(kind, parent_id?)` — max numeric id + 1, zero-padded to the pattern's declared width (ADR 0022)
- [x] 10.7 `Page[Entity]` pagination via a2kit's generic page-tsv routing
- [x] 10.8 Tests covering every entity-crud spec scenario (incl. if_version paths + next_id)

## 11. Conversion: opinionated per-format dispatch (ADR 0021 / R142)

- [x] 11.1 `conversion/dispatch.py` — `select_engine(path)` + `fallback_chain_for(path)` encoding the R142 table (pdf→docling, docx→pandoc `--track-changes=all`, pptx→markitdown+python-pptx notes, xlsx→markitdown, html→trafilatura, legacy→LibreOffice headless then re-dispatch). No `conversion.yml`.
- [x] 11.2 Wire all engines as HARD deps in `pyproject.toml` (docling, pypandoc/pandoc, markitdown, python-pptx, trafilatura, readability-lxml, html2text, openpyxl; LibreOffice system binary). AGPL/GPL engines excluded on license grounds.
- [x] 11.3 `ConversionResult` = `{body_markdown, fidelity, lost, warnings, engine}`; engine identifier + version persisted in stub frontmatter `conversion` block
- [x] 11.4 `conversion/fidelity.py` — composite heuristic (output/input length ratio + retained-structure deltas + encoding-garbage density) → `high|partial|failed`
- [x] 11.5 Primary-engine failure walks the format's fallback chain before declaring `failed`; failed conversion still writes a stub (`fidelity: failed`)
- [x] 11.6 Inline `> [!warning]` callout prepended when `fidelity != high`. NO `entity.reconvert` verb.
- [x] 11.7 Tests for each spec scenario (engine selection per format; fallback-chain walk; high/partial/failed; no-reconvert-verb assertion)

## 12. EntityRouter attachment verbs

- [x] 12.1 `entity.upload` — dual-mode: inline `file` bytes XOR local `path` (both/neither → `input` error `upload_mode_ambiguous`); path mode copies (never moves) the original; write binary to `raw/` or `artifacts/` (by `attachment_role`); create stub (ADR 0022)
- [x] 12.2 `entity.download` — return binary referenced by entity's `attachment` field; `no_attachment` typed error otherwise
- [x] 12.3 Wire conversion (synchronous in v0.1 via Group 11 dispatch; async pipeline is backlog)
- [x] 12.4 Source-stub body-edit warn behavior (`source_stub_body_edited` reason in result)
- [x] 12.5 Tests for attachment-pipeline spec scenarios (both upload modes; mode-ambiguous rejection)

## 13. Surfaces + reconciler (ADR 0022)

- [x] 13.1 Surface detection: derive originating `surface` (claude.ai / claude-code / cursor / cli) from transport/principal context; record `unknown` when transport id unavailable (a2kit ask A2)
- [x] 13.2 Activity entries tagged with `surface`
- [x] 13.3 Reconciler divergence scan (used by `admin.reconcile`): created / modified / deleted / orphan (file_pattern violation) categories vs the graph index; re-index changed entities; NEVER silent auto-move
- [x] 13.4 Tests: Obsidian-created file reconciled in; pattern violation reported as orphan not moved; surface tagged on a write

## 14. GraphRouter

- [x] 14.1 `routers/graph.py` — `backlinks / broken_refs / validate_vault / contained_in / contains / walk / proposed_edges` via a2kit `@read` / `@list_`
- [x] 14.2 `broken_refs` enrichment: fuzzy-match `suggested_targets` (RapidFuzz over node names; threshold tunable)
- [x] 14.3 `validate_vault` grouped report shape per spec; includes summary counts by check type
- [x] 14.4 `walk` implements unique-node bounded BFS with `edge_filter`
- [x] 14.5 `proposed_edges` returns `[]` (reserved namespace for v0.2+)
- [x] 14.6 Tests for graph-index spec scenarios

## 15. AdminRouter

- [x] 15.1 `routers/admin.py` — `health / reindex / reconcile / audit_log / profile_get / profile_set / instance_info / export_vault` via a2kit verbs with `visibility="cli"` metadata
- [x] 15.2 `health` — checks: vault writable? graph.duckdb up-to-date? config dir readable? `.a2kay/` present?
- [x] 15.3 `reindex` — calls graph_indexer over the vault; idempotent; reports rows changed
- [x] 15.4 `reconcile` — uses Group 13 divergence scan; created/modified/deleted/orphan report; interactive prompts; never silent auto-move
- [x] 15.5 `export_vault` — serialize vault to plain folder snapshot (exit-cost defense per S5 north star)
- [x] 15.6 Audit log readback (`audit_log` verb) — page-tsv output; filter by verb/principal/time/result
- [x] 15.7 Tests for admin verbs

## 16. CLI parity + ergonomics

- [x] 16.1 Verify every router verb exposes a corresponding CLI subcommand via a2kit's verb decorators (ADR 0010) — test_cli_parity asserts all 30 verbs registered with correct router slugs
- [x] 16.2 `--format` flag on read/list verbs: page-tsv (default for terminals) / json / tsv — provided by a2kit per-tool (read/list_ decorators)
- [x] 16.3 `a2kay --help` curated grouping by router; not a dump — a2kit CLI builder mounts one sub-command per router slug
- [ ] 16.4 Piping support: `a2kay grep ... | a2kay entity update --from-stdin` — deferred (a2kit ask A5; only `--code` reads stdin today; bolt-on when A5 lands)
- [x] 16.5 Exit codes per a2effect error class — automatic from `AppError.kind` mapping; test_cli_parity asserts kinds on the typed errors

## 17. First-light integration

- [x] 17.1 Run a2kay against `~/Documents/Knowledge/` as `kay-demo` instance; verify bootstrap installs `.a2kay/` and ontology resolves Robin's existing files
- [x] 17.2 `graph.validate_vault()` returns expected warnings (lazy-tolerance for un-frontmattered Calls/Journals — count + sample)
- [x] 17.3 End-to-end flow: `entity.create` a new ADR under P136, verify Timeline-emit, verify backlinks update, verify audit log
- [x] 17.4 Upload an xlsx via CLI (path mode) to a project, verify conversion stub fidelity + binary retention
- [x] 17.5 Concurrency smoke: read → external edit → `update` with stale `if_version` → assert conflict file written, canonical preserved
- [x] 17.6 Read README.md for new contributors / onboarding the second instance (`kay-alt`)

## 18. Quality gates

- [x] 18.1 `ty` type check passes
- [x] 18.2 `ruff` lint passes
- [x] 18.3 `pytest` coverage ≥80% on routers + services
- [x] 18.4 a2kit `lint` + Rego policies pass
- [x] 18.5 a2kit `check` runtime snapshot passes
