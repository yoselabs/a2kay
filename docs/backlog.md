# a2kay backlog

Parked work, ordered roughly by when it becomes relevant. Not a commitment — a
place so loose ends don't live only in chat. The active change sequence is in
the project memory; this is everything deliberately deferred *out* of it.

## Tracks & sequencing (2026-07-06)

The spec/cleanup-hygiene track is **closed** — the baseline no longer describes a
single removed verb or dead type; it matches the shipped surface. Everything below
is forward work, and it clusters into three tracks:

- **Track 1 — "calls actually work" (the flagship), GATED.** Audio calls →
  transcribed into the KB. Three items form one arc: (a) the **remote-projection-
  worker DESIGN** — a *decision*, not just code (Robin's MacBook as a remote worker
  that drains the `pending` queue); this is the **gate**. (b) projection engines
  whisper/OCR + offline-bake — blocked on (a) (no point baking whisper locally if it
  runs remote). (c) drop-path/FTP ingest — how calls really arrive; depends on
  Track 2. Do not start (b)/(c) before the (a) design call.
- **Track 2 — autonomy substrate — DONE (2026-07-07).** Was ~80% pre-shipped by
  attachment-projection (bus + scheduler + spoke + scheduled jobs). Closed the real
  remainders: `serve-runs-jobs` (enable the runtime in the shipped serve + prove
  the real on-serve wiring), `cron-schedules` (croniter — first-class cron beyond
  intervals), `fs-watcher` (event-driven out-of-band edit detection via watchfiles
  → reconcile → bus). The `ChangeEvent` bus + reactive triggers were already real,
  so `a2kay-daemon`/`a2kay-job-autonomy` as originally framed are fully covered.
  Only follow-on left: scoped reconcile (below).
- **Track 3 — deferred features / longer-horizon.** a2kit substrate follow-ups
  (below), `format=link` served retrieval, body-structure schema, remote exposure,
  v0.1+ search graph-boost.

## Post-migration — HIGHEST priority once the K→vault migration is fully wrapped

- **Convert `intro` from a tool into an auto-fetched MCP resource** (Alex, 2026-07-11).
  The `intro` verb may be unnecessary. The better pattern is what the (unofficial)
  Home Assistant MCP does: expose orientation/skill content as an **MCP resource**
  the agent fetches on its own, e.g. `skill://home-assistant-best-practices/SKILL.md`
  read from the server, rather than a tool the agent must be told to call. Goal:
  a2kay's ontology/skills/active-context orientation becomes a resource (or resource
  set) that a connecting client surfaces/attaches automatically, so the agent is
  oriented without a mandatory first `intro` tool call.
  - **Investigate first:** how does the HA MCP get the agent to auto-fetch the
    resource? (resource `annotations`/`priority`, server-`instructions` pointing at
    the resource URI, client auto-attach heuristics, or a `SKILL.md` convention?)
    Determine the actual mechanism before designing a2kay's version.
  - a2kay already exposes `kay://entity/{type}/{id}` entity resources
    (`register_entity_resources` in `app.py`); this extends the same resource surface
    to orientation/skill docs (`skill://…` or `kay://intro`), and possibly retires or
    thins the `intro` tool. Cross-refs the deferred `meta.feedback` idea (both use
    the resource/instructions channel).
  - Sequenced **after** all migration + K freeze; this is the first organism-layer
    (D13) work item once content-completeness is proven.

## Near-term follow-ups

- **The `structured-knowledge-ingestion` sequence is COMPLETE (2026-07-22).** Its six
  steps shipped across seven changes; `reactive-verification` was the last one. Nothing
  from that arc remains open — the follow-ups it *generated* are below and are new work,
  not leftovers.

- **Seed drift: a live vault never picks up IMPROVEMENTS to seeded files** (design gap,
  Alex 2026-07-25). `install_bootstrap` copies every seed skip-if-exists, so a *new*
  file (a new kind, a new job) reaches an existing vault, but a *changed* file
  (a better constitution rule, an improved kind YAML or template) does not — the vault
  keeps its old copy forever. The two ends we have today are "skip everything" (drift
  accumulates silently) and `--force` "clobber everything" (destroys accrued/overridden
  content, which is exactly what skip-if-exists exists to protect). There is no middle.
  This is why the `source`-vs-`artifact` rule below has to be hand-copied.

  Worth designing (not yet — deferred): a **dry-run reconcile surface** mirroring the
  `extract-shared-sources` / migration-writer pattern. It diffs each shipped seed against
  the live file and reports what the seed *adds* that the vault lacks — for the
  constitution, at `##`-scope and bullet granularity — letting the operator apply
  selectively rather than all-or-nothing. Could surface as a `validate_vault` finding
  ("seed drift: N shipped rules absent since this vault was seeded") plus an
  `admin.reconcile_seeds` verb. The install marker already records the pack chain; adding
  a per-file seed hash would make drift detectable without a full diff. Generalizes
  beyond the constitution to ontology and templates — the constitution is just the
  sharpest case because its rules are the thing the software most actively improves.
  Note this may also feed the "constitution as vault data vs software artifact" question:
  if rules increasingly ship from the pack, is the vault the right home for all of them,
  or only for the vault-specific accruals?

- **Land the `source`-vs-`artifact` rule in the LIVE K vault** (human-gated, from
  source-vs-artifact-authoring-rule). The rule ships in the kernel constitution seed, so
  every new vault gets it — but per the seed-drift item above, an existing vault will
  **not** pick it up. Copy the `## strength` section from
  `bootstrap/packs/kernel/constitution.md` into the live `.a2kay/constitution.md` by hand
  (append it if the file exists; if the vault has no constitution at all, the seed lands
  on the next install as a new file and no hand-copy is needed). Until then the guidance
  reaches no real write path, and `migrate-researches-projects` is the change that will
  feel it first.

- **Daemon restart is manual, and deferred** (operational, 2026-07-25). The owner daemon
  on `:8000` runs whatever build it last started; nothing auto-restarts it onto new code.
  Restart drops attached sessions, so it stays a deliberate act (menu-bar Restart, or
  `launchctl kickstart -k gui/$(id -u)/dev.a2kay.menubar`). Parked here so it is not
  forgotten: until it happens, none of the shipped changes are live in the running
  instance. Auto-reload-on-new-build is a possible future nicety, not a priority.

- **Inbox adoption receipt — DONE (2026-07-26, `inbox-adoption-receipt`).** The drop
  folder is a synced conveyor the owner is meant to clear, but adoption had no
  acknowledgement. The `inbox_file` already stored `origin_path`; now the `intro` inbox
  section surfaces it, so the pending list cross-references the folder — the owner sees
  what was captured and is safe to delete. Covers pending files; a classified file leaving
  the triage list is itself the "done" signal. A fuller *all-status* ledger (an
  `admin.list_adopted_inbox` verb over linked + unlinked, for confirming the whole folder
  is drained) stays a possible follow-up — not built, because the timing rule ("anything
  older than a couple sweeps is captured") plus the pending receipt already answers the
  practical question.

- **Watch the evidence-proposal queue for noise** (from reactive-verification 6.1).
  Not yet answerable: the matcher has never run against the real vault, because the owner
  daemon has not been restarted onto this build. The knobs, if it turns out noisy, are
  `_MAX_PROPOSALS` (5 per arriving document) and `_LEX_ROWS` (25 search rows scanned) in
  `services/evidence_matcher.py` — deliberately constants, not config, until a number
  proves it needs turning. The signal to watch is the `pending_evidence` count in
  `validate_vault`: a queue nobody drains is worse than no queue, because it teaches the
  owner to ignore an `info` finding.

- **The evidence search pass is O(open statements) per arriving document** (from
  reactive-verification). Statements are derived and fileless, so they are not in the
  search index — the *document* is. The pass therefore runs one FTS query per open
  statement rather than one query per document. Correct and fast at current vault scale;
  if open statements reach the thousands it wants inverting (index statement content, query
  once with the document's text). Not worth doing speculatively.

- **L0/L1 ontology split — DONE (2026-07-23, `lean-l0-ontology`).** Measured cause: the
  type menu was 4711 of 6291 chars (75%), because `ontology` and `where_to_look` both
  enumerated all 18 kinds and the type line carried write-time structure. Fixed by
  folding `location` onto the type line and tiering `shape`/`required_relations`/
  `composition` to L1. Manifest 6291 → 4686 empty / 5125 loaded; ceiling came **down**
  6800 → 5500 for the first time. A share assertion (menu < 65% of manifest) now
  attributes a regression instead of absorbing it. Next real conversation is at roughly
  30 kinds: a menu that pages, or that scopes to the kinds a vault actually uses.

- **Trim `stats.per_type` to non-zero kinds — DONE (2026-07-25, `lean-stats-nonzero`).**
  `stats` reported a `count: 0` row for every registered-but-unused kind, so on a fresh
  vault it was 18 lines of zeros — 584 chars, the 2nd-largest L0 section. Now reports only
  present kinds. Empty-vault manifest 4686 → 4149 (stats 584 → 47); `nodes_total` and the
  sum invariant unchanged. A registered-but-unused kind is already in the `ontology` menu,
  so this is fewer bytes *and* better information.

- **a2kit MCP-result `_meta` emit hook** (substrate, from surface-hardening F1).
  a2kit 0.49.2 exposes **no hook** for a verb to attach an MCP-result `_meta`
  (`anthropic/maxResultSizeChars`) or emit a protocol `ResourceLink` — its `_meta`
  is an unrelated internal descriptor concept. So surface-hardening models
  `resource_link` and the ceiling **inside a2kay's own response models** and defers
  the client size-hint. Achieving the `_meta[anthropic/maxResultSizeChars]` inline-
  text hint (so a very large text body is client-truncated rather than dropped)
  needs an a2kit substrate change: a per-result `_meta` emit seam threaded into the
  FastMCP tool-result envelope. Do it in the a2kit dev context. Safety (1 MiB
  ceiling + resource_link) is fully met without it; the hint is a display nicety.

- **~~a2kit app-declared default `internal_uds`~~ — MOOT** (2026-09-11). a2kit is gone
  (`fastmcp-native-composition`); a2kay binds the spoke itself, so there is no
  substrate affordance left to ask for. Original item below for context.
  (substrate, from serve-runs-jobs).
  a2kit's `internal_uds` is a serve-invocation flag only — no App/runtime field is
  read as a default. So the shipped Docker image enables the job runtime via the
  CMD `--internal-uds`, but a bare local `a2kay serve` still needs the flag. Clean
  fix = an a2kit affordance for an App to declare that its `serve_services` need
  the spoke, so a2kit auto-provisions a per-instance UDS when any registered
  service requires it. Then `a2kay serve` runs a2kay's jobs flag-free everywhere.
  Do it in the a2kit dev context.

- **~~Local operator sessions run jobs-inert~~ — DONE** (resolved by
  `fastmcp-native-composition`, confirmed 2026-09-11). `serve()` now passes
  `enable_spoke=True` unconditionally and the internal spoke binds its own ephemeral
  loopback port, so there is no `--internal-uds` flag left to forget: jobs and
  projection run on a plain `a2kay serve`. Original finding below for context.
  (found 2026-07-10, researches-remediation pilot). The `.claude.json` MCP entry launches `a2kay serve --transport stdio
  --no-code-mode` with no `--internal-uds`, so the job-trigger service is inert:
  `artifact.created/updated` never fires `project-attachment`, and entities sit at
  `projection_status: pending` forever in interactive sessions. Until the a2kit
  auto-provision fix above lands, either add `--internal-uds <path>` to the local
  serve invocation, or project out-of-band (the remediation pilot's recipe:
  `a2kay.services.projection.project()` + `entity_update` body/status — verified
  equivalent to the job's write).

- **~~Hybrid search indexes only entity BODY, not frontmatter~~ — DONE**
  (2026-07-14, `timeline-seed-archive-skip-frontmatter-search`). `_chunk_rows`
  now also emits one chunk per reified statement (`content`, `node_uri` =
  `statement_uri(...)`) and a title/aliases chunk (entity's own `node_uri`),
  on both the full build and the incremental `update_file` path. Original
  finding kept below for context. (found 2026-07-11,
  Alex-flagged + verified). `services/search/index.py:115` feeds `doc.body` to
  `chunk_markdown`; frontmatter is never chunked. But core knowledge lives in
  frontmatter: the `statements:` array (each statement's `content`), `title`,
  `aliases`, `status`, register item status. So a statement's text is NOT
  full-text searchable unless echoed in a body, and searching a person by alias
  or an artifact by title misses. Fix = index selected frontmatter fields as
  their own chunks (statement content first — it's reified into nodes already, so
  the chunk can carry the statement node_uri for graph-join; then title/aliases).
  Ride the ontology engine change. **Alex considers frontmatter-indexing
  important.**

- **Template render context omits verb params → self-referencing placeholders
  survive verbatim** (found 2026-07-10, researches-remediation pilot).
  `_compose_document` renders `{{ key }}` against the merged frontmatter itself,
  so a template line like `parent: "{{ parent }}"` (scoping_doc.md) or
  `of: "{{ parent }}"` (timeline.md) resolves to its own literal text unless the
  caller passes that key in `frontmatter` — `entity_create`'s `parent` param is
  never added to the render context. Every scoping_doc/timeline created without
  an explicit frontmatter `parent`/`of` ships a literal `{{ parent }}`. Fix =
  thread the create verb's `parent` (and other params) into the render context,
  or blank unresolved self-references. Workaround codified in the migration
  runbook (I11: always pass `parent` explicitly).

- **ENFORCE zero broken refs at the gate (HARD INVARIANT, Alex 2026-07-14).** A broken ref
  is not allowed in the KB — zero is the bar, not "few." The write/sync gate (validation-service)
  SHOULD treat a *new* broken ref as **block** severity (ratchet-baselined for known historical
  ones), so a migration or edit that introduces a dangling `[[link]]`/relation cannot land. Today
  broken_refs is warn-only. Also: `graph_validate_vault` currently reflects a **changed-only**
  index — old unchanged entities keep pre-migration pending edges, so bare-`evidence` strings that
  are no longer edges under `generic-edge-extraction` still show until a **full `admin.reindex`**.
  Add: (a) a full-reindex step in the sync/gate path or expose `admin.reindex` on the operator
  surface, (b) block-on-new-broken-ref. Illustrative `[[me]]`/`[[wikilinks]]` in PKM-research prose
  must be escaped as code so they aren't parsed as links. Feeds the ingestion constitution.

- **`graph_validate_vault` treats non-link text as wikilinks → false-positive
  broken_refs drown out real ones** — LARGELY RESOLVED 2026-07-14 by change
  `generic-edge-extraction`. Edges now come only from declared relations or
  explicit `[[wikilinks]]`, and `broken_refs` reports only `authored='wikilink'`
  pending edges — so the two dominant false-positive classes (`evidence:` list
  strings ~65, plain `attributed_to` names ~8) no longer appear at all (they are
  statement properties, never edges). **Remaining sub-case:** illustrative body
  wikilinks inside prose *about* wiki-link conventions (`[[me]]`, `[[wikilinks]]`
  in R-series identity/PKM research, ~11 of the original 84) are genuine `[[...]]`
  syntax and still surface as pending — a separate, smaller concern (fenced-code /
  illustrative-prose exclusion, or escaping those examples in the source). Original
  finding below for context. (found 2026-07-11, researches-remediation QA
  gate). At migration end the validator reported **84 broken_refs, all false
  positives**: ~65 were `evidence:` list strings (citation text + URLs, never
  entity links), ~8 were plain-text `attributed_to` names / project aliases
  ("Kitchen", "Michal Wojcik"), ~11 were illustrative example wikilinks inside
  PKM/identity-design prose (`[[me]]`, `[[wikilinks]]`, `[[Wiki-Link]]`,
  `<Your Name>` — legit content in research *about* wiki-link conventions). Zero
  were real dangling links. The count grew from ~7 (first migration) to 84 as
  evidence backfill + decision promotion added more such text, so the signal is
  now fully buried — the check can no longer catch a genuine broken link. Fix =
  the resolver must only consider real `[[wikilink]]` syntax in link-bearing
  fields (`link`, `parent`, `of`, body wikilinks), and MUST exclude `evidence:`
  entries and `attributed_to` plain-name values outright. Consider not resolving
  `[[...]]` that sits inside fenced/inline-code or clearly-illustrative prose.
  Until fixed, `graph_validate_vault` output must be read modulo this quirk.

- ~~**No path-based attachment upload for the local operator**~~ (found 2026-07-10;
  RESOLVED 2026-07-22 by `attachment-ingestion`). The inline `file: bytes` param is
  deleted; `create`/`update` take a `file_path` the server reads itself, registered
  only when the caller shares the filesystem (stdio or a loopback bind). Files that
  are *not* on the server's machine arrive via the `A2KAY_INBOX_DIR` drop folder and
  the `adopt-inbox` sweep.

- **Attachment ingestion Phase 2 — the FastMCP `FileUpload` MCP-App widget**
  (deferred by `attachment-ingestion`, governed by ADR 0034 §4). The in-chat
  drag-and-drop ingress for claude.ai / Desktop / mobile, ≤10 MB, riding the reused
  session auth with bytes off the model context. **Gated**: ADR 0034 requires a
  Claude Code CLI PoC and an end-to-end widget↔a2kay validation on claude.ai before
  this is built. Until it lands, a remote (non-loopback) deployment has the drop
  folder as its only ingress — which is by design, not an oversight.

- **Attachment ingestion Phase 3 — guarded server-fetch-URL** (deferred by
  `attachment-ingestion`, ADR 0034 §5). A `file_url` param the server fetches, with
  SSRF guards: https-only, private/link-local/metadata ranges blocked post-DNS *and*
  on every redirect, size + timeout caps. Deferred until a web-source need bites —
  it is real hardening work with no current consumer.

- **Watcher-driven reactivity for the adopt sweep** (deferred by
  `attachment-ingestion`). The sweep is interval-only (`2m`) because the change bus
  carries only vault entity events. `services/watcher.py` could watch the drop
  directory too (`awatch` is variadic over paths), but its filter accepts only `.md`
  and its per-burst action is hardcoded to `reconcile()`. Worth doing only if the
  2-minute latency is felt.

- **Reaching already-installed vaults with new bootstrap kinds/jobs** (surfaced by
  `attachment-ingestion`). `install_bootstrap` is skip-if-exists, so the `inbox_file`
  kind and the `adopt_inbox` job land in an existing vault only under `force=True`.
  This is a general gap for every future pack addition, not specific to this change.

- **a2kit HTTP/spoke alias parity** (substrate, low priority). After the
  `type`/`id`/`format` renames, the MCP wire correctly exposes bare
  `type`/`id`/`format` (a2kit's FastMCP `__signature__` path honors
  `Field(alias=…)`), but a2kit's HTTP/FastAPI + internal-spoke transport bind by
  the raw Python identifier (`type_`/`id_`/`format_`) because `Body(embed=True)`
  ignores the nested Pydantic alias. Fix = teach a2kit's
  `_force_body_binding_for_wire_params` to carry the alias into the `Body` key.
  Internal-only transport (loopback jobs), **not** the OKF external contract
  (MCP + frontmatter, already clean). Do it in the a2kit dev context, not here.

- **~~Persist R142 refresh + client-matrix spike into design docs~~ — DONE**
  (2026-07-06). The build-vs-buy *converter* matrix (docling/pandoc/markitdown/
  trafilatura/RapidOCR/faster-whisper, licenses, offline-bake, exclusions) is in
  **ADR 0033**; the *retrieval* client-matrix (Resources minority-consumed → the
  explicit `fetch_resource` tool; large media → `resource_link`; 1 MiB ceiling;
  the deferred `_meta[maxResultSizeChars]`≈500k hint + a2kit substrate gap) is now
  **`docs/design/retrieval-surface.md`**.

## Feature work (post surface-hardening / attachment-projection)

- **projection engines: audio (whisper) + image (OCR) + offline-bake.** The
  `attachment-projection` orchestration shipped against the *existing* converters
  (convert-md: markitdown/pymupdf4llm/trafilatura) only. The immediate follow-on (ADR 0033)
  adds the new engine slots — `faster-whisper` + ffmpeg for audio, RapidOCR for
  images (both MIT/Apache, offline-bakeable, `HF_HUB_OFFLINE=1`, fail-loud; never
  route audio through markitdown) — and their offline-bake. The `call` kind (audio)
  declares `projection` when its engine lands. No orchestration change is needed:
  dispatch picks the engine by attachment format, so a baked audio/image engine is
  slotted into `conversion.dispatch` and the projecting kind just declares
  `projection`.
- **multi-instance projection-worker role flag + remote projection backend
  (Track 1 GATE — design first).** The `project(attachment_path)` seam
  (`services/projection.py`) is written thin so a remote/worker backend can slot in
  without touching the job orchestration (ADR 0033 "scale=future"). This is the
  **design decision that unblocks the flagship**: a projection-worker role flag
  (dedicated instances that only drain the `pending` queue) + the remote backend
  behind the seam (Robin's MacBook as the worker). Needs an ADR — how a light
  a2kay instance hands a `pending` node's source bytes to a remote worker and gets
  the projected body back (queue-drain protocol, auth, byte transfer, offline-bake
  location). Ship the local path only until this lands.
- **~~remove the dead `raw_signal` bootstrap type~~ — DONE** (2026-07-06,
  `retire-preprojection-attachment-model`). Removing it surfaced broader
  pre-projection spec drift the prior two changes left behind, so the change
  also reconciled six baseline specs (entity-crud/audit-log/surface-reconciler/
  vault-search/bootstrap-ontology/validation-service) to the shipped surface.
- **~~`next_id` spec reconciliation~~ — DONE** (2026-07-06,
  `reconcile-next-id-spec`). Removed the stale `surface-reconciler` requirement
  describing the removed `entity.next_id` verb; the mint behavior is fully speced
  in `entity-crud`'s Create requirement ("no separate `next_id` verb"). This was
  the last baseline requirement naming a removed verb — the removed-verb baseline
  drift is now fully reconciled.
- **drop-path / FTP ingest job.** How calls really arrive: audio uploaded
  separately, a job picks it up and *mints* the entity (not agent-driven
  `create(file=…)`). First real autonomous job consumer.
- **`format=link` served retrieval.** `download(...,format=link)` now returns a
  durable `kay://attachment/...` resource_link (surface-hardening F1); over-ceiling
  binaries are refused over the wire. Deferred: actually *streaming* those bytes
  out-of-band — served-token-URL first; truly-internet-public is its own
  security-reviewed change. The resource_link is stable, so this change needs no
  wire change here.
- **~~a2kay-daemon~~ — DONE** (2026-07-07, `fs-watcher`). The `ChangeEvent` bus
  already existed (attachment-projection); the missing piece was the automatic
  driver → an on-serve `watchfiles` watcher runs `reconcile` on out-of-band `.md`
  edits, closing the freshness gap event-drivenly.
- **~~a2kay-job-autonomy~~ — DONE** (2026-07-06/07). Scheduler + loopback `ctx` +
  scheduled jobs shipped by attachment-projection; `serve-runs-jobs` turned the
  runtime on in the shipped serve + integration-proved it; `cron-schedules` added
  cron beyond intervals.
- **scoped reconcile** (fs-watcher optimization, from `fs-watcher`). The watcher
  runs a *full-vault* `reconcile` per debounced burst — idempotent + cheap at
  personal scale, but it rescans everything (including a2kay's own writes, which
  content-hash makes no-ops). `watchfiles` reports the exact changed paths; a
  scoped reconcile that only re-indexes those paths would cut the per-burst cost.
  Deferred until the full-scan cost actually bites.
- **Batched/incremental index-on-write** (perf, observed 2026-07-09 during the
  K→a2kay bulk Researches/ migration). `entity_create`/`entity_update` each call
  `index_vault()` synchronously (`routers/_entity_helpers.py`), which does a full
  `_iter_md_files` walk + reparse of *every* markdown file in the vault, not an
  incremental update — cost grows with total vault size, so migration batches got
  visibly slower as the vault crossed ~150-200 entities (this is separate from
  `scoped reconcile` above, which is the watcher's own full-vault pass, not the
  per-write call inside entity CRUD). Two independent fixes worth having:
  (a) scope the per-write index to just the touched entity/edges instead of a
  full walk (same idea as scoped reconcile, applied to the write path); (b)
  debounce/batch writes that land within a short window (e.g. 10s-60s) into one
  index pass instead of one per call, no-op if nothing changed since the last
  pass. **Partial fix shipped 2026-07-09** (mid-migration, escalated from perf-only
  to urgent once traced as the corruption's root cause — see the WAL-corruption
  entry below): `index_vault` now content-hash-short-circuits the owner-level
  `upsert_node`/`set_prop` (the biggest `node_prop` churn contributor) when a
  file's content AND path are unchanged since the last index — cut per-write
  `node_prop` churn from O(vault size) to O(1) for the overwhelming majority of
  unchanged files. Still does a full `_iter_md_files` walk + full edge
  reprocessing every call (walk is cheap; edges still need it for pending-ref
  auto-resolution) — (a) above (scope the walk itself) and (b) (debounce/batch
  across calls) are still open, now lower-urgency since the corruption trigger is
  addressed.
- **Search-store schema version + auto-rebuild** (robustness, 2026-07-08). `graph_store`
  carries a `SCHEMA_VERSION` and migrates/rebuilds on mismatch; `SearchStore` does **not** —
  its incremental write path (`_insert_rows`) inserts into whatever table already exists,
  with no schema-version check. A stale `search.duckdb` from an older a2kay (e.g. one built
  with an `HNSW`/`vss` index this build no longer loads) therefore breaks *writes* silently
  until the file is hand-cleared — exactly the failure that masqueraded as the MCP write
  crash on 2026-07-08 (root cause: stale HNSW index + `is_error` envelope hid it). Fix: give
  `SearchStore` a `SCHEMA_VERSION` and rebuild-on-mismatch (mirror `graph_store`), so a stale
  derived DB self-heals instead of wedging. `search.duckdb` is fully derived (rebuildable
  from `.md`), so an auto-drop-and-rebuild is safe. Deferred — the caches are clean now and
  the class is understood; do before the next search-schema change ships.
  **2026-07-09 update**: a related-but-distinct failure hit both `search.duckdb`
  *and* `graph.duckdb` (which already has `SCHEMA_VERSION`) mid-migration — not a
  schema mismatch but a corrupted WAL that DuckDB's own FTS extension couldn't
  replay (`Cannot drop entry "fts_main_search_chunks" because there are entries
  that depend on it`), crashing the MCP server on startup. Root cause looks like
  an abrupt process termination while a WAL was mid-write (both files are pure
  derived state per `duckdb_sidecar.py`'s own docstring, so moving them aside and
  letting `index_vault`/search-rebuild regenerate from the `.md` files fixed it
  cleanly, no data lost). `SCHEMA_VERSION`-mismatch detection wouldn't have caught
  this specific failure mode (the schema was fine, the WAL replay itself was
  broken) — worth folding a "WAL replay failed → auto-drop-and-rebuild" fallback
  into the same self-healing effort, not just a version check.
  **Root cause found 2026-07-09**: this was not random — it recurred with the
  identical `node_prop`/`source-24` signature after a second heavy write burst
  (a fork batch making ~190 tool calls). `index_vault`'s unconditional per-write
  `DELETE FROM node_prop WHERE node_uri = ?` × every node in the vault, every
  single call, was almost certainly what tripped DuckDB's ART-index delete bug —
  large delete-heavy churn on an indexed table is exactly that bug class's known
  trigger. The content-hash short-circuit shipped under "Batched/incremental
  index-on-write" above removes the vast majority of that churn, so this should
  no longer reproduce at anywhere near the same rate — but auto-rebuild-on-WAL-
  failure is still worth having as a backstop regardless of root cause.
- **Body-structure schema** (Robin's idea, decided-deferred). Per-kind required/
  key headings as a custom ontology layer (never JSON Schema); template seeds,
  validation checks. Deferred until there's a consumer.
- **Partial writes / body-diff on `entity.update`** (decided-deferred, 2026-07-08).
  Token-frugal edits: extend `entity.update` with optional `body_old`/`body_new`
  (a native-`Edit`-style diff, mutually exclusive with the full-`body` replace),
  reusing `if_version` + the existing conflict-file machinery; a non-matching
  `body_old` returns a "re-read the entity" hint, non-unique returns "add context
  or replace_all". Frontmatter stays **whole-submit** (small; list-element diffs
  are awkward and pointless — resend the array). Scope is body-only because
  `entity.read` returns frontmatter as a **dict**, not text, so a frontmatter
  text-diff would force `read` to also emit canonical YAML — inflating every read,
  which fights the token goal that motivates this. **Deferred: the array-resend
  cost only bites entities with *many* statements (none exist yet — `acme` had 2),
  and scalar edits already field-merge cheaply.** Build when large prose bodies or
  many-statement entities make the resend actually hurt.
- **Statement-aware git merge driver** (open concern, 2026-07-08). Cross-machine
  conflicts (two computers push divergent edits to the same entity) are handled by
  the **sync layer** (`services/sync.py` + `git_porcelain`), not `if_version`
  (which only guards same-vault local races). Git does a **line-based** merge:
  distinct appended statements usually auto-merge; overlapping edits leave conflict
  markers, which a2kay **detects** (`has_conflict_markers`) and **pauses** on
  (`SyncConflictError` → resolve the named nodes via `entity.update`, then
  `synchronize` again) — never indexing marker-broken YAML, never pushing a bad
  merge. What's missing is a *semantic* three-way merge of the `statements` block
  (a git `merge=union`-style or custom driver) so heavy concurrent editing of the
  same statements doesn't fall back to manual resolution. Deferred until multi-
  machine concurrent editing actually collides in practice.
- **Evidence-kind surface — artifact-only vs re-introduce `raw_signal`** (open, 2026-07-08).
  The shipped evidence kind is `artifact` (`strength`, `default_strength: documented`);
  a call transcript or web-signal synthesis is modelled as an `artifact` (attachment
  projected into a deliverable), so both are already citable — no build needed today.
  `raw_signal` is **not** a current kind (legacy; folded into attachment+artifact; still
  named in the ingestion design docs as "the evidence side"). Open question: keep the
  evidence surface to **artifact-only** (clean, one kind), or **re-introduce a distinct
  `raw_signal`/evidence kind** to separate *captured proof* (ID scan, call recording,
  web snapshot) from *produced deliverable* (a deck you authored). Also: if `note`/
  `research`/`person` should be directly citable, each needs a `strength` field. Rule to
  fold into the step-6 constitution: "does this source deserve to be found again as a
  discrete thing?" → own entity; else aggregate into one synthesis entity; else don't
  evidence it. Deferred until the captured-vs-produced line actually bites.

## Longer-horizon

- **Feedback loop** (`meta.feedback` verb) — in-band way for an agent/user to report
  friction ("this verb was unhandy / confusing / missing") at the moment it's felt;
  the missing *input edge* of the a2sdlc self-improving loop. Sink = indexer-skipped
  markdown in `.a2kay/feedback/` (files-in-git, not an ontology kind), auto-correlated
  with a recent-window of `audit_log` rows as the "story." Lands *after* `lean-ontology`
  (reuses its `intro` `when_to_use` channel to advertise itself). Brief proposal +
  open folder-placement decision + retrieval maturation ladder (read-folder → digest
  agent → platform) captured as a full proposed change: **`openspec/changes/add-feedback-loop/`**
  (proposal + design + specs + tasks; lands after `lean-ontology`). Longer-horizon
  rung-2/rung-3 maturation vision in **`docs/design/feedback-loop.md`**.
  - **Errors should route to the feedback loop** (Alex, 2026-07-11). When a write/read
    raises an error that is NOT plain human/input error — an unexpected/`bug`/`infra`
    kind, a repeated `policy` friction, a "this should have worked" case — the typed
    error's `hint` should invite the agent to call the `feedback` tool and report the
    friction, which accumulates back to the owners. This makes every failure a signal
    into the self-improving loop rather than a dead end, and it's the pattern to embed
    in **every** MCP server we ship, not just a2kay. Design points: gate on `kind`
    (don't nag on ordinary `input` errors like `id_exists`); dedupe/rate-limit so the
    same recurring error doesn't spam the feedback sink; auto-attach the failing
    verb+reason+recent `audit_log` window as the "story" (same correlation the
    `meta.feedback` sink already does). Depends on the `meta.feedback` verb above.

- **Event-sourced timelines** (D9, deferred per design A-2 of
  `timeline-seed-archive-skip-frontmatter-search`, 2026-07-14). The companion
  `timeline.md` now seeds one dated `- {{ created }} — Created.` entry on
  container create — that closes the "hollow timeline" gap. Auto-*appending*
  further entries on every subsequent `updated` touch was explicitly rejected
  (write-amplification, noise); appending on genuine child-milestone events (a
  new decision landing, a stage opening) is a separate, larger feature — parent
  write-amplification, idempotency on reindex, and which child types count are
  all open design questions. Build only when a real consumer wants richer
  timelines than the dated seed.

- **Remote exposure** — claude.ai auth (OAuth-DCR vs token), public ingress
  (shen/Traefik/Tailscale), multi-tenant. Open ADRs; defer to Morgan-onboarding.
- **v0.1+ search** — graph-boost (the real differentiator: vectors co-located
  with the graph in DuckDB → join to backlinks/containment), HyDE (thin, reuses
  the LLM adapter), cross-encoder rerank.
