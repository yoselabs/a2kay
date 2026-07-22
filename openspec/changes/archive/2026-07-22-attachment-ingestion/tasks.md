Tests-first throughout (AGENTS.md §2): each implementation task is preceded by the test
that fails without it. `make check` green at the end of every numbered group.

Scope is Phase 1 only. Phase 2 (the FastMCP `FileUpload` widget) and Phase 3 (guarded
`file_url`) are explicitly out of scope — see design.md § Non-Goals.

## 1. Prerequisite bug fixes (independent of any ingress)

- [x] 1.1 Test: attaching the same `attachment_name` twice leaves exactly one `attachments`
      entry, with the second file's `size`/`media_type`, and a name-less `entity.download`
      on that entity still succeeds (today it fails `ambiguous_attachment`).
- [x] 1.2 Change `_attach` in `routers/_entity_attachments.py` to upsert the `attachments`
      frontmatter entry by `name` instead of appending (design D4).
- [x] 1.3 Test: ingesting the same file three times is idempotent — one entry, byte-identical
      stored file.
- [x] 1.4 Raise `_MAX_ATTACHMENT_BYTES` from 100 MiB to 1 GiB (design D10) and assert in a
      test that `WIRE_BYTES_LIMIT` is unchanged at 1 MiB, so the two caps stay distinct.

## 2. Remove the inline-bytes ingress

- [x] 2.1 Test: the MCP tool schemas for `create` and `update` declare no byte/base64-string
      `file` parameter on any transport (mcp-surface delta).
- [x] 2.2 Delete the `file: bytes | None` param from `EntityRouter.create` and
      `EntityRouter.update` in `routers/entity.py` (design D1). `_attach(file: bytes, ...)`
      keeps `bytes` as its internal parameter.
- [x] 2.3 Migrate every existing test call site that attaches via `file=` to the new
      path-based ingress (task 3.x) — sweep the suite in this change, not after.
- [x] 2.4 Confirm no internal caller regressed: `ctx` (jobs), the CLI verb derivation, and
      the bootstrap jobs never passed `file=`; add a guard test if one is cheap.

## 3. Local ingest by path

- [x] 3.1 Test: `entity.update(type=..., id=..., file_path=<tmp file>)` stores the bytes under
      the entity's attachments directory, names the attachment from the path's basename, and
      records the `attachments` entry.
- [x] 3.2 Test: a `file_path` naming a directory or a FIFO fails `attachment_not_a_file` and
      the path is never opened for reading.
- [x] 3.3 Test: a file whose `stat()` size exceeds the store cap fails `attachment_too_large`
      without its contents being read into memory.
- [x] 3.4 Test: an explicit `attachment_name` still wins over the basename, and a
      traversal-bearing name is rejected `invalid_attachment_name`.
- [x] 3.5 Add `file_path: str | None`, keeping `attachment_name` / `attachment_media_type` /
      `attachment_role`, to `create` and `update`; implement the read helper that asserts
      `is_file()` then the `stat()` cap **before** `read_bytes()` (design D3), then delegates
      to `_attach`.

## 4. Same-host schema gate for `file_path`

- [x] 4.1 Test: under stdio and under HTTP bound to `127.0.0.1`, the `create`/`update` tool
      schemas include `file_path`; under a non-loopback bind neither does, and the tool set
      is the same thirteen in all three cases (mcp-surface delta).
- [x] 4.2 Compute `same_host` in `serve.build_serve_server` from `transport` plus the bind
      host (`127.0.0.1`, `::1`, `localhost` → true) and thread it into
      `fastmcp_server_from_components`.
- [x] 4.3 In `fastmcp_server.py`'s registration loop, when `same_host` is false register
      `create`/`update` with a `__signature__` that omits `file_path` (the existing
      `_error_wrap` already sets `__signature__`, which is what FastMCP introspects) —
      schema absence, not a runtime raise (design D2).
- [x] 4.4 Verify the frozen-thirteen surface invariant tests still pass unchanged — this
      change alters tool *parameters*, never the tool set.

## 5. The `inbox_file` kind

- [x] 5.1 Test: after bootstrap install, the `inbox_file` kind is registered with
      `shape: leaf` and the fields `title`, `status`, `sha256`, `origin_path`, `adopted_at`,
      and with no `projection` block.
- [x] 5.2 Add `src/a2kay/bootstrap/packs/kernel/ontology/inbox_file.yml` (+ a template if the
      kernel convention wants one) and list the kind in `packs/kernel/pack.yml` (design D7).
      Note: the ontology has no `k_status` field — the quarantine flag is a plain `status`.

## 6. The adopt sweep

- [x] 6.1 Test: with `A2KAY_INBOX_DIR` unset, or naming a missing path, the sweep succeeds,
      adopts nothing, and reports that no inbox is configured.
- [x] 6.2 Test: dotfiles, `~$*`, and `.part` / `.tmp` / `.crdownload` / `.download` /
      `.icloud` entries are skipped without error.
- [x] 6.3 Test: a file whose mtime is inside the settle interval is skipped, and is adopted on
      a later sweep once settled.
- [x] 6.4 Test: an oversized file and a disallowed media type are each skipped and reported,
      with no `inbox_file` created.
- [x] 6.5 Test: adopting creates an `inbox_file` with `status: unlinked` carrying the bytes as
      its attachment; no other entity in the vault is modified; an audit entry is emitted.
- [x] 6.6 Test: re-running the sweep over the same drop directory creates no second entity,
      and the source file is still present (never deleted or moved).
- [x] 6.7 Test: two byte-identical files with different names (`report.pdf`, `report (1).pdf`)
      produce exactly one `inbox_file`.
- [x] 6.8 Write `src/a2kay/bootstrap/jobs/adopt_inbox.py` implementing the per-file algorithm
      of design D6, declared `{"name": "adopt-inbox", "schedule": "2m", "triggers": []}`,
      reading the drop directory from `A2KAY_INBOX_DIR` (design D10), and add its stem to
      `BOOTSTRAP_JOB_NAMES` in `bootstrap/install.py`.

## 7. Triage surfaces

- [x] 7.1 Test: `meta.intro(sections=["inbox"])` lists the unlinked inbox files with their
      names and media types, and omits any whose `status` is no longer `unlinked`.
- [x] 7.2 Add an `inbox` entry to `_ALL_SECTIONS` in `routers/meta.py`, an `InboxSection`
      model on `IntroResult` in `routers/responses.py`, and the builder in
      `services/discovery.py` (design D8).
- [x] 7.3 Test: `graph.validate_vault` emits one `unlinked_inbox` finding per unlinked inbox
      file and the report's `summary` counts them; a triaged file produces no finding.
- [x] 7.4 Append `unlinked_inbox` `SchemaFindingRow`s in `graph.validate_vault` before the
      summary is derived — the summary auto-derives from `row.check`, so no summary code and
      no signature change are needed.

## 8. Close out

- [x] 8.1 Amend ADR 0034: narrow clause ① from "stdio only" to the same-host rule, and record
      that the store cap moved to 1 GiB. Leave its Status as Proposed — the widget validation
      gates are still unmet.
- [x] 8.2 Update `docs/backlog.md`: resolve "No path-based attachment upload for the local
      operator"; add follow-ups for Phase 2 (widget), Phase 3 (`file_url`), watcher-driven
      reactivity for the sweep, and reaching already-installed vaults with the new kind/job
      (design § Open Questions 2).
- [x] 8.3 `make check` green across the whole codebase, no carve-outs (AGENTS.md §1).
