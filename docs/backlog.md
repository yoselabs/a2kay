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

## Near-term follow-ups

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

- **a2kit app-declared default `internal_uds`** (substrate, from serve-runs-jobs).
  a2kit's `internal_uds` is a serve-invocation flag only — no App/runtime field is
  read as a default. So the shipped Docker image enables the job runtime via the
  CMD `--internal-uds`, but a bare local `a2kay serve` still needs the flag. Clean
  fix = an a2kit affordance for an App to declare that its `serve_services` need
  the spoke, so a2kit auto-provisions a per-instance UDS when any registered
  service requires it. Then `a2kay serve` runs a2kay's jobs flag-free everywhere.
  Do it in the a2kit dev context.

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
  (docling/pandoc/markitdown/trafilatura) only. The immediate follow-on (ADR 0033)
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

- **Remote exposure** — claude.ai auth (OAuth-DCR vs token), public ingress
  (shen/Traefik/Tailscale), multi-tenant. Open ADRs; defer to Morgan-onboarding.
- **v0.1+ search** — graph-boost (the real differentiator: vectors co-located
  with the graph in DuckDB → join to backlinks/containment), HyDE (thin, reuses
  the LLM adapter), cross-encoder rerank.
