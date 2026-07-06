# a2kay backlog

Parked work, ordered roughly by when it becomes relevant. Not a commitment — a
place so loose ends don't live only in chat. The active change sequence is in
the project memory; this is everything deliberately deferred *out* of it.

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

- **a2kit HTTP/spoke alias parity** (substrate, low priority). After the
  `type`/`id`/`format` renames, the MCP wire correctly exposes bare
  `type`/`id`/`format` (a2kit's FastMCP `__signature__` path honors
  `Field(alias=…)`), but a2kit's HTTP/FastAPI + internal-spoke transport bind by
  the raw Python identifier (`type_`/`id_`/`format_`) because `Body(embed=True)`
  ignores the nested Pydantic alias. Fix = teach a2kit's
  `_force_body_binding_for_wire_params` to carry the alias into the `Body` key.
  Internal-only transport (loopback jobs), **not** the OKF external contract
  (MCP + frontmatter, already clean). Do it in the a2kit dev context, not here.

- **Real-KB / eval-vault cleanup** (data, not code — from `id-link-format`).
  Surfaced by folder-primary identity, these are import/cleanup items:
  - 4 `id_mismatch`: project 74 (fm=60), project 95 (fm=P095), research 150
    (fm=R150), research 84 (fm=R084) — drop the `P`/`R` prefixes, reconcile
    frontmatter to folder.
  - 4 duplicate folder-number sets that collide to one node: `052`, `103`,
    `140`, and `146` (×3: alanya-bicycles + bmo-companion + Pied Piper Hotels-payments) —
    renumber at import.

- **Persist R142 refresh + client-matrix spike into design docs.** The
  build-vs-buy converter research (docling/markitdown/pandoc/trafilatura/
  RapidOCR/faster-whisper, licenses, offline-bakeable, Marker=GPL excluded,
  never route audio through markitdown) and the retrieval client-matrix
  (Resources minority-consumed; large media → `resource_link` + explicit
  `fetch_resource` tool; `_meta[anthropic/maxResultSizeChars]`≤500k) currently
  live only in the memory + explore transcript. Fold into
  `docs/design/` when `attachment-projection` lands (that's what consumes it).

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
- **multi-instance projection-worker role flag + remote projection backend.** The
  `project(attachment_path)` seam (`services/projection.py`) is written thin so a
  remote/worker backend can slot in without touching the job orchestration (ADR 0033
  "scale=future"). Deferred: a projection-worker role flag (dedicated instances that
  only drain the `pending` queue) + the remote backend behind the seam. Ship the
  local path only for now.
- **~~remove the dead `raw_signal` bootstrap type~~ — DONE** (2026-07-06,
  `retire-preprojection-attachment-model`). Removing it surfaced broader
  pre-projection spec drift the prior two changes left behind, so the change
  also reconciled six baseline specs (entity-crud/audit-log/surface-reconciler/
  vault-search/bootstrap-ontology/validation-service) to the shipped surface.
- **`next_id` spec reconciliation** (spec debt, orthogonal to the above).
  `surface-reconciler` still carries a stale `### Requirement: next_id allocates
  the next free id for a type` — but `next_id` was folded into `create` (ADR 0032,
  folder-path identity); the router docstring confirms "folds the old `next_id`".
  A separate reconciliation pass should REMOVE that requirement (and sweep for any
  other baseline requirement naming a removed verb — the last sweep found only
  this one still standing). Kept out of `retire-preprojection-attachment-model` to
  hold that change to the single pre-projection-attachment theme.
- **drop-path / FTP ingest job.** How calls really arrive: audio uploaded
  separately, a job picks it up and *mints* the entity (not agent-driven
  `create(file=…)`). First real autonomous job consumer.
- **`format=link` served retrieval.** `download(...,format=link)` now returns a
  durable `kay://attachment/...` resource_link (surface-hardening F1); over-ceiling
  binaries are refused over the wire. Deferred: actually *streaming* those bytes
  out-of-band — served-token-URL first; truly-internet-public is its own
  security-reviewed change. The resource_link is stable, so this change needs no
  wire change here.
- **a2kay-daemon** — filesystem watcher + change-event hook seam (generalize the
  hardcoded `_search_update` subscriber into a post-commit `ChangeEvent` bus).
  Independent of the spoke; closes the out-of-band-edit freshness gap.
- **a2kay-job-autonomy** — scheduler + job-side `ctx` over `a2kit.spoke.client`
  + first scheduled job. Builds on the shipped spoke foundation.
- **Body-structure schema** (Robin's idea, decided-deferred). Per-kind required/
  key headings as a custom ontology layer (never JSON Schema); template seeds,
  validation checks. Deferred until there's a consumer.

## Longer-horizon

- **Remote exposure** — claude.ai auth (OAuth-DCR vs token), public ingress
  (shen/Traefik/Tailscale), multi-tenant. Open ADRs; defer to Morgan-onboarding.
- **v0.1+ search** — graph-boost (the real differentiator: vectors co-located
  with the graph in DuckDB → join to backlinks/containment), HyDE (thin, reuses
  the LLM adapter), cross-encoder rerank.
