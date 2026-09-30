## 0. Preconditions

- [ ] 0.1 Confirm `server-owned-history`, `attachments-behind-a-blob-store`, `entity-is-fields-and-meta`, `links-as-values` and `error-catalogue` are archived, in that order; verify with `openspec list` and `openspec validate mcp-wire-v2 --strict`
- [ ] 0.1a Before archive: rebase the REMOVED+ADDED 'intro assembles an IMA-style multi-module manifest' (discovery-handshake) onto the text archived by server-owned-history; the ADDED "…of entities, not files" must keep history's "no git, sync or history element" rule and bring back no sync section
- [ ] 0.1b Before archive: rebase the MODIFIED 'The MCP tool surface is exactly the lean set' (mcp-surface) onto the text archived by server-owned-history (twelve tools, `sync` on no surface) — this delta takes it to ten
- [ ] 0.1c Before archive: rebase the MODIFIED 'create and update attach a local file by path, guarded' and 'Attaching the same name twice upserts rather than appends' (entity-attachments) onto the text archived by attachments-behind-a-blob-store (NFC, `attachment_name_collision`, `attachment_binary_as_text`, `lfs_missing`, `sha256`, identical bytes write nothing — already merged here)
- [ ] 0.1d Before archive: rebase the MODIFIED 'A write names the keys it changes' (entity-crud) onto the text archived by entity-is-fields-and-meta (read-patch-write; unreadable timestamp survives — already merged here)
- [ ] 0.1e Before archive: rebase the MODIFIED 'Create entity resolves file pattern from schema' (entity-crud) onto the text archived by entity-is-fields-and-meta and error-catalogue (`id_required`, `id_exists` with `details.ref`, `server_owned_key`, `{n}` as position)
- [ ] 0.1f Before archive: rebase the MODIFIED 'Update preserves untouched fields' and 'Delete refuses if required-relation incoming' (entity-crud) onto the text archived by error-catalogue (`entity_unreadable` leaves the file alone; `referenced_required` with `details.referrers`)
- [ ] 0.1g Before archive: rebase the REMOVED 'Read returns frontmatter, body, and resolved relations' (entity-crud) onto the text archived by error-catalogue; the ADDED 'Read returns the entity: fields, body, meta and relations' carries its codes (`not_found`, `entity_unreadable{ref, cause}`)
- [ ] 0.1h Before archive: rebase the MODIFIED 'wrong-input errors carry their valid set' (self-correcting-errors) onto the text archived by error-catalogue (codes `unknown_type`/`invalid_argument`) — this delta renames the examples to `query` and `attachment`
- [ ] 0.1i Before archive: re-read every other MODIFIED block in `specs/` against the then-current main specs (`openspec validate --strict` fails on a missing header, not on stale prose); in particular `optimistic-concurrency` as archived by error-catalogue still names `entity.update`/`entity.read` and `frontmatter` — decide whether this change needs a delta for it
- [ ] 0.2 Record the baseline in the test file headers: `list_tools()` bytes, `intro` output-schema bytes, tool count, tools without description (13 / ~25 KB / 9 KB / 6 at 7add8c4); verify by a throwaway script run against the current server

## 1. Contract tests first (all red)

- [ ] 1.1 `tests/contracts/test_mcp_vocabulary.py`: walk live `list_tools()` input and output schemas incl. `$defs`; fail on the ten forbidden property names; call each tool once on a seeded vault and fail on any `kay://` result string — verify it fails today naming `path`, `frontmatter`, `node_uri`
- [ ] 1.2 `tests/contracts/test_mcp_tool_list.py`: exactly the ten names; every tool described and carrying the four annotations with the D6 values; compact JSON ≤ 12,288 bytes; `intro` output schema ≤ 3,072 bytes; equals a committed snapshot — verify it fails today
- [ ] 1.3 Import-linter contract in `pyproject.toml` per design D12.3, replacing the frontmatter_io allowlist and file_pattern contracts — verify `lint-imports` reports the four current non-`files` importers
- [ ] 1.4 Rewrite `tests/test_mcp_surface_invariant.py` and `tests/routers/test_mcp_surface.py` to the ten prefix-free names, and add the duplicate-MCP-name refusal test — verify red
- [ ] 1.5 Rewrite `tests/routers/test_wire_type_param.py` to pin `ref` on `read`/`update`/`delete`/`move`/`attachment` and `type`+`title` on `create`; rewrite `tests/test_file_path_same_host_gate.py` for `attach` — verify red
- [ ] 1.6 Scenario tests for each delta: read shape, create/update/delete/move shapes, `unset`, set+unset refusal, query rows and `where={"path": …}`, search entity grouping and non-entity exclusion, `attachment` bytes/link/ambiguous/ceiling, feedback id, resource rendering and browse refs, intro sections/`unindexed_files`/no `where_to_look`, instructions text, per-surface names — verify red

## 2. Naming and composition

- [ ] 2.1 `routers/_base.py`: replace `canonical_name_override` with `mcp_name`; add `description` override and annotations to `VerbMarker` — verify `tests/test_verb_derivation.py` updated and green
- [ ] 2.2 `verb_derivation.py`: spoke name `<slug>_<leaf>`, MCP name `mcp_name or leaf`, CLI `<slug> <leaf>` — verify the per-surface naming test passes
- [ ] 2.3 `mcp/server.py`: register tools under the MCP name with description and annotations; refuse duplicates; drop `attach` off-host — verify 1.2, 1.4 and the same-host gate test pass

## 3. Wire models and verbs

- [ ] 3.1 `wire/models.py`: new `EntityRead`, `CreateResult`, `WriteResult`, `DeleteResult`, `EntitySummary`, `SearchHit`, `AttachmentResult`, `FeedbackResult`, `ContextOverlayResult`, intro section models per design D3/D7; delete `MoveResult`, `DownloadResult`, `ResourceLink`, `WhereLine` — verify pyrefly clean
- [ ] 3.2 `routers/entity.py`: `read(ref)`, `create(type, title, id?, parent?, fields?, body?, attach?)`, `update(ref, title?, fields?, unset?, …)`, `delete(ref)`, `move(ref, parent)`, new `attachment(ref, name?, format)`; delete `download`, `fetch_resource` — verify entity scenario tests pass
- [ ] 3.3 `routers/graph.py`: `query` rows `{ref, type, id, title}`, ref arguments, `path` no longer structural (in `services/retrieval.py`); `validate_vault` CLI-only — verify query tests pass
- [ ] 3.4 `routers/search.py` + `services/retrieval.py`: group chunks by owning entity, statement chunks to subject, drop ownerless chunks, remove `scope` — verify search tests pass
- [ ] 3.5 `routers/meta.py` + `services/feedback_store.py`: `feedback` returns `{id, …}`; feedback and context-overlay writes go through `services.files.documents` — verify feedback tests and 1.3 progress
- [ ] 3.6 `services/discovery.py`: remove `where_to_look` and `location`, rows as refs, add `unindexed_files`, shrink the intro model — verify intro tests and `tests/test_lean_l0_ontology.py` budget pass
- [ ] 3.7 `routers/admin.py`: add CLI-only `admin locate <type/id>` — verify a CLI test prints file, attachment location and node URI for a seeded entity
- [ ] 3.8 `mcp/resources.py`: render the entity resource from the read model; browse rows `ref | title`; index text points at `read(ref)` — verify resource tests pass
- [ ] 3.9 `app.py`/`serve.py`: new instructions text (design D9) — verify `tests/test_server_instructions.py` updated and green
- [ ] 3.10 Remove the last non-`files` importers of `frontmatter_io`/`document`/`file_pattern` (validation baseline via the file storage) — verify `lint-imports` green

## 4. Jobs

- [ ] 4.1 `jobsdk/ctx.py`: new argument and return types on both backends; `ctx.attachment(ref, name)`; rehydration map covers every verb's model — verify `tests/services/jobs/test_loopback_ctx.py` pins that in-process and spoke return the same types
- [ ] 4.2 Bundled jobs `adopt_inbox`, `extract_shared_sources`, `project_attachment`, `intro_regen`, `profile_regen` on the new models (design D11) — verify each job's test passes under `admin run_job` and the spoke

## 5. Close

- [ ] 5.1 Regenerate the `list_tools()` snapshot, review the diff, and record the measured sizes (tools, KB, intro schema KB) in the snapshot test header — verify 1.1 and 1.2 green
- [ ] 5.2 Update `docs/glossary.md` (ref, fields, meta; no path on the wire) and the MCP section of the README — verify `codespell` green
- [ ] 5.3 Handover note for the owner with the read-only grep command from design D13 for the vault's prompt/skills/constitution text; the agent does not run edits against `~/Documents/Knowledge`
- [ ] 5.4 `make check` green across the whole codebase
- [ ] 5.5 `openspec validate mcp-wire-v2 --strict` passes

## Amendment 2026-10-01 (Alex)
- [ ] A.1 Rework the spec deltas for eight tools (`find` = search + query; `move` → `update(parent)`), `intro(kind)`, and field refusals that carry `intro(kind)`
