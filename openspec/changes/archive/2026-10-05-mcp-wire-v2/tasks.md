## 0. Preconditions

- [x] 0.1 Confirm `server-owned-history`, `attachments-behind-a-blob-store`, `entity-is-fields-and-meta`, `links-as-values` and `error-catalogue` are archived, in that order; verify with `openspec list` and `openspec validate mcp-wire-v2 --strict`
- [x] 0.1a Before archive: rebase the REMOVED 'intro assembles an IMA-style multi-module manifest' and the ADDED '…of entities, not files' (discovery-handshake) onto the then-current main text; keep history's "no git, sync or history element" rule, `asks`, and no `inbox`/`verification`
- [x] 0.1b Before archive: rebase the MODIFIED 'The MCP tool surface is exactly the lean set' (mcp-surface) onto the then-current main text — this delta takes it from twelve tools to eight
- [x] 0.1c Before archive: rebase the MODIFIED 'create and update attach a local file by path, guarded' and 'Attaching the same name twice upserts rather than appends' (entity-attachments) onto the text archived by attachments-behind-a-blob-store
- [x] 0.1d Before archive: rebase the MODIFIED 'A write names the keys it changes' (entity-crud) onto the text archived by entity-is-fields-and-meta
- [x] 0.1e Before archive: rebase the MODIFIED 'Create entity resolves file pattern from schema' (entity-crud) onto the text archived by entity-is-fields-and-meta and error-catalogue (`id_required`, `id_exists` with `details.ref`, `server_owned_key`, `{n}` as position)
- [x] 0.1f Before archive: rebase the MODIFIED 'Update preserves untouched fields' and 'Delete refuses if required-relation incoming' (entity-crud) onto the text archived by error-catalogue (`entity_unreadable`; `referenced_required` with `details.referrers`; `children:`)
- [x] 0.1g Before archive: rebase the REMOVED 'Read returns frontmatter, body, and resolved relations' (entity-crud) onto the text archived by error-catalogue; the ADDED 'Read returns the entity…' carries its codes
- [x] 0.1h Before archive: rebase the MODIFIED 'wrong-input errors carry their valid set' (self-correcting-errors) onto the text archived by error-catalogue — this delta names `find`, `attachment` and the codes `invalid_filter`, `bad_order`, `unknown_section`
- [x] 0.1i Before archive: rebase the three MODIFIED optimistic-concurrency blocks onto the text archived by error-catalogue (its `current` on delete)
- [x] 0.1j Before archive: re-read every other MODIFIED block in `specs/` against the then-current main specs (`openspec validate --strict` fails on a missing header or scenario, not on stale prose)
- [x] 0.2 Record the baseline in the test file headers: at bc1e6b4, 12 tools, `list_tools()` 23,411 B, output schemas 13,387 B, 9,832 B without them; re-measure with the same method against the then-current server

## 1. Contract tests first (all red)

- [x] 1.1 `tests/contracts/test_mcp_vocabulary.py`: walk live `list_tools()` input schemas incl. `$defs` and one seeded result per tool; fail on the eleven forbidden property names and any `kay://` result string — verify it fails today naming `path`, `frontmatter`, `node_uri`, `score`
- [x] 1.2 `tests/contracts/test_mcp_tool_list.py`: exactly the eight names; four annotations with the D6 values; no `outputSchema`; compact JSON ≤ 12,288 bytes; equals a committed snapshot — verify it fails today
- [x] 1.3 Import-linter contract in `pyproject.toml` per design D12.3, replacing the frontmatter_io allowlist and file_pattern contracts — verify `lint-imports` reports the current non-`files` importers
- [x] 1.4 Extend the dotted-name description test into the names-resolve test (D12.4) over descriptions, instructions, `user.fix`, `map.routes[].call` and catalogue hints; add `tests/contracts/test_intro_routes.py` (D12.5) — verify red
- [x] 1.5 Rewrite `tests/test_mcp_surface_invariant.py` and `tests/routers/test_mcp_surface.py` to the eight prefix-free names; add the duplicate-MCP-name refusal test — verify red
- [x] 1.6 Rewrite `tests/routers/test_wire_type_param.py` to pin `ref` on `read`/`update`/`delete`/`attachment` and `type`+`title` on `create`; rewrite `tests/test_file_path_same_host_gate.py` for `attach` — verify red
- [x] 1.7 Scenario tests for each delta: read shape with outline/link_counts/defaulted, `links` rows (order, cap cutting mentions first, `text` on mentions, waiting `ref: null`, no `contained_in`), `ancestors` root first and no `parent`; `find(edge=…)` and `undeclared_edge`; create/update/delete shapes, `unset`, set+unset refusal, reparent by `update(parent=)`; name addressing (one, several → `ambiguous_ref`, none → `not_found` hint); create dedupe (retry, after window, different content, explicit id); `find` filters, order, text tiers, text+order, facet, summary, `path` refused, cursor binding; `attachment` bytes/link/ambiguous/ceiling; feedback id; resources incl. `kay://intro`; intro sections refusal, `map`, `intro(kind)`, `unindexed_files`, no `memory`/`where_to_look`; field refusals carry `details.kind`; instructions owner line and missing-kernel variant; per-surface names — verify red

## 2. Naming and composition

- [x] 2.1 `routers/_base.py`: replace `canonical_name_override` with `mcp_name`; add `description` override and annotations to `VerbMarker` — verify `tests/test_verb_derivation.py` updated and green
- [x] 2.2 `verb_derivation.py`: spoke name `<slug>_<leaf>`, MCP name `mcp_name or leaf`, CLI `<slug> <leaf>`; graph `query` declares `mcp_name="find"`; `search` and `validate_vault` lose `mcp` — verify the per-surface naming test passes
- [x] 2.3 `mcp/server.py`: register tools under the MCP name with description and annotations and without `output_schema`; refuse duplicates; drop `attach` off-host — verify 1.2, 1.5 and the same-host gate test pass
- [x] 2.4 Check in Claude Code that a tool without `outputSchema` still shows its structured result (design D18); if not, publish one-line schemas and re-pin 1.2 — Claude Code was not reachable from the implementing worktree; fastmcp 3.4.4 was verified in-memory to return `structuredContent` with no `outputSchema` (`tests/test_fastmcp_server.py`). D18 kept; the owner checks Claude Code on first use

## 3. Wire models and verbs

- [x] 3.1 `wire/models.py`: `EntityRead`, `CreateResult`, `WriteResult`, `DeleteResult`, `EntityRow`, `FindPage` (`total`, `facets`), `AttachmentResult`, `FeedbackResult`, intro section models (`MapSection`, `KindStructure`) per design D3/D7; delete `MoveResult`, `DownloadResult`, `ResourceLink`, `WhereLine`, `MemorySection`, `ContextOverlayResult`, `StatsSection.per_type`, `UserSection.source`; MCP-facing `SearchHit` carries `ref` — verify pyrefly clean
- [x] 3.2 Address resolution: one resolver for every addressing argument (`type/id`, else a name over `node_key`), raising `ambiguous_ref` with candidates or `not_found` with the `find` hint — verify the addressing scenarios pass
- [x] 3.3 `routers/entity.py`: `read(ref, section?)` with `links` and `ancestors` built on main's `_links` (one edge query, titles joined from nodes, no per-row read), `create(type, title, id?, parent?, fields?, body?, attach?)`, `update(ref, version, title?, parent?, fields?, unset?, body?, force?, attach?)` with reparenting, `delete(ref, version?, force?)`, new `attachment(ref, name?, format)`; delete `move`, `download`, `fetch_resource` — verify entity scenario tests pass
- [x] 3.4 Create dedupe: `create_fp` column in the graph node table (schema bump re-derives), the 15-minute lookup inside the write scope, no-op result with the `deduplicated:` warning — verify the dedupe scenarios pass
- [x] 3.5 `routers/graph.py` `query` (`find`): `edge` on link walks, `text` routed to the search tiers after the filter ref set, rows as `EntityRow`, `path`/`uri` out of structural keys and `order`, `@class` values, `facet` (GROUP BY over the full match set), cursor fingerprint covering `text`/`facet` — verify graph-index and vault-search scenarios pass
- [x] 3.6 `summary` rows: build the string from `node_prop` plus kind defaults, no document read (refusing-store fixture) — verify the summary scenarios pass
- [x] 3.7 `routers/search.py` + `services/retrieval.py`: `search` off MCP, hits named by `ref`, `scope` removed; `match_evidence` reads `ref` — verify its job test passes
- [x] 3.8 Ontology: `summary:` and enum `classes:` in `core/schema.py` and the meta-schema; declare them on the bundled kinds — verify ontology-engine scenarios pass
- [x] 3.9 `services/discovery.py` + `routers/meta.py`: `kind` argument, refused unknown `sections`, `map` (kinds, live, recent by `when`, routes), stats without `per_type`, `unindexed_files`, `user.fix` naming `create`; remove `memory`, `where_to_look`, locations — verify intro tests and the L0 budget pass
- [x] 3.10 Field refusals (`validation_failed` with a field check, `link_target_kind`) attach `details.kind` from the same builder as `intro(kind)` — verify the self-correcting-errors scenarios pass
- [x] 3.11 `routers/meta.py` + `services/feedback_store.py`: `feedback` returns `{id, …}` and writes through `services.files.documents` — verify feedback tests and 1.3 progress
- [x] 3.12 Retire `intro_regen`: delete the bundled job, its bootstrap install, `write_context_overlay` and `ctx.write_context_overlay` — verify the bootstrap pack test and 1.3 progress
- [x] 3.13 `routers/admin.py`: CLI-only `admin locate <type/id>` — verify a CLI test prints file, attachment location and node URI for a seeded entity
- [x] 3.14 `mcp/resources.py`: entity resource from the read model; browse rows `ref | title`; index text points at `read(ref)`; new `kay://intro` — verify resource tests pass
- [x] 3.15 `app.py`/`serve.py`: instructions with the owner line from the kernel, computed per session (or at start where the transport cannot), ≤ 600 chars — verify `tests/test_server_instructions.py` updated and green
- [x] 3.16 Remove the last non-`files` importers of `frontmatter_io`/`document`/`file_pattern` — verify `lint-imports` green

## 4. Jobs

- [x] 4.1 `jobsdk/ctx.py`: new argument and return types on both backends; `ctx.attachment(ref, name)`; `ctx.update(..., parent=)`; delete `ctx.move` and `ctx.write_context_overlay`; rehydration map covers `FindPage` and every verb's model — verify `tests/services/jobs/test_loopback_ctx.py` pins that in-process and spoke return the same types
- [x] 4.2 Bundled jobs `adopt_inbox`, `extract_shared_sources`, `project_attachment`, `match_evidence`, `profile_regen` on the new models (design D11) — verify each job's test passes under `admin run_job` and the spoke

## 5. Close

- [x] 5.1 Regenerate the `list_tools()` snapshot, review the diff, and record the measured sizes (tools, KB) in the snapshot test header — verify 1.1 and 1.2 green
- [x] 5.2 Update `docs/glossary.md` (ref, name addressing, fields, meta, `find`, facet, summary, lifecycle class; no path on the wire) and the MCP section of the README — verify `codespell` green
- [x] 5.3 Handover note for the owner with the read-only grep command from design D13, plus: delete `.a2kay/jobs/intro_regen.py` and `.a2kay/context.distilled.md`, add `summary:`/`classes:` to the vault's kind copies; the agent does not edit `~/Documents/Knowledge`
- [x] 5.4 `make check` green across the whole codebase
- [x] 5.5 `openspec validate mcp-wire-v2 --strict` passes
- [x] 5.6 Close bead a2kay-8cb (folded here, design D19); the owner deletes the superseded untracked draft `openspec/changes/entity-read-relations/` from the main checkout (it is the UI session's file, not this branch's)

## 6. Benchmark

- [x] 6.1 Delete `tests/contracts/_legacy.py`; the question runner calls the eight tools directly — verify every case that passed through the shim still passes
- [x] 6.2 Move `tests/coldvault/questions.yml` to the final spelling: q09 as `find(type="capture", where={"status": "new"}, order="when", limit=5)`; drop `include_sensitive` from p09 or mark it sensitivity-only; add the tags this change lands (`sort`, `domain-time`, `aliases`) to `CAPABILITIES` where their cases now pass — `aliases` (q03) and `recency` (p05) added; q09 still fails because its ground truth reads 20 arrival dates from `extra.k_frontmatter.date` (migration data, C4), so `sort`/`domain-time` stay out
- [x] 6.3 Add a case for each proposal "Agent questions" row marked "no case yet" (owner line, what is live, what is new, decisions in a month, latest journal, facet by status, `intro(kind)`, attachments, entity page, owners by edge), each one call with a byte ceiling — verify they pass

## 7. Web UI needs (added 2026-10-05, `docs/research/mcp-feedback/ui-needs-response.md`)

- [x] 7.1 `find(parent="/")`: entities under no parent, combinable with every filter — verify the graph-index roots scenario
- [x] 7.2 `children` on `find` rows, `ancestors` and `links` rows when above zero, one count query per response — verify the child-count scenarios
- [x] 7.3 `order="title"`/`"-title"` — verify the order-by-title scenario
- [x] 7.4 `intro(kind=…)` returns every part of a field (`list`, `one_of`, `inherited_from`, nested inline fields); `routers/ontology._describe` uses the same definition and drops nothing — verify the discovery-handshake and ontology-engine scenarios
- [x] 7.5 The `name` tier matches a title or alias prefix (≥ 3 characters) after exact names, from the graph — verify the vault-search prefix scenario
- [x] 7.6 `version_conflict.details.current` is the `read` model — verify it equals a read's dump
- [x] 7.7 Optional renderer hook in `mcp/server.py` adds `_meta["a2kay/html"]`, never touching `structuredContent` — verify the mcp-surface renderer scenarios
- [x] 7.8 Principal `ui` for an MCP client named `a2kay-ui` — verify the audit-log scenario
- [x] 7.9 Re-measure `list_tools()` against the 12 KB budget and re-pin the snapshot

## Amendment 2026-10-01 (Alex)
- [x] A.1 Rework the spec deltas for eight tools (`find` = search + query; `move` → `update(parent)`), `intro(kind)`, and field refusals that carry `intro(kind)` — done 2026-10-04 with the review's wave-3 amendments (`docs/research/mcp-feedback/README.md` item 14)
