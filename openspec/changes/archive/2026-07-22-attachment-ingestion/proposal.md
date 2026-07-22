## Why

Getting a binary *into* the vault is broken and, worse, silently corrupting. `entity_create/update(file: bytes)` takes inline bytes over the MCP wire, but an LLM caller cannot hand over raw bytes — and passing a **path string** to that `bytes` param gets it UTF-8-encoded and written as the file's *content* (a real bug we hit repeatedly). Every binary in the K→vault migration (health PDFs, genome VCFs, decks, photos, 155 MB call recordings) had to be **hand-copied** into the entity's `.attachments/` directory as a workaround.

Four research passes settled the landscape (see `docs/adr/0034-attachment-ingestion-mode-matched-widget-first.md` and `scratchpad/mcp-*` findings):

- **MCP has no native file-upload primitive.** All binary crosses the wire as base64 in JSON tool args (~10 KB practical cap; blocks PDFs). Elicitation is text-only; Resources are outbound-only. The SEP-2631 upload flow is an **unmerged draft** — nothing to build on yet.
- **No client (claude.ai / Desktop / ChatGPT / Gemini) documents handing a user-attached file's bytes to a third-party MCP server.** Chasing web-chat upload is dead capital.
- **But MCP Apps (SEP-1865, Final) changes the picture:** an in-chat widget's tool call rides the **already-authenticated session** (the sandbox CSP structurally forbids any other network path), and its arguments **bypass the model context**. **FastMCP ≥3.2 ships this turnkey as a `FileUpload` provider** — and a2kay's `fastmcp>=3.4` pin already clears it. Confirmed live on claude.ai + Desktop + **mobile**.

The conclusion (ADR 0034): there is no single ingress. **Match the mechanism to the deployment mode**, remove the inline-bytes footgun, and — crucially for how the user actually works — make a **synced cloud-drive folder (Google Drive / iCloud) a first-class drop zone the agent adopts and proactively triages.** The user's real workflow is "upload the file to a folder from my phone or desktop, then have the agent notice it and ask me what it is" — not "base64 a PDF through a chat box."

**ADR 0034 is Status: Proposed (under validation)**, so this change is **phased** — and **this change is scoped to Phase 1 only**: the parts that don't depend on unvalidated client behavior (path ingest, bug fixes, the drop-folder inbox). §4 (the widget) and §5 (URL fetch) below are recorded here for continuity but are **out of scope**; they become their own changes once their gates clear.

## What Changes

**1. Remove the footgun.** Delete the inline `file: bytes` param from the public `entity_create/update` verbs outright. `bytes` survives only as the internal parameter of the `_attach` sink method. (Amends ADR 0033, which had kept `create(file=)`; the real reason is base64-through-the-model's-context — token blowup + the path-string corruption.)

**2. Local ingest — `file_path`.** Add a `file_path` param the server reads from disk itself, **registered only when server and caller share a host** — stdio *or* a loopback bind — by schema absence, not a runtime `if remote: raise`. `stat()`-cap + `is_file()` **before** reading (no 20 GB slurp, no FIFO hang). This **amends ADR 0034 clause ①**, which said "stdio only": the owner-bridge shipped after that ADR, so the primary local mode is now loopback HTTP on `127.0.0.1:8000`, and a stdio-only gate would remove `file_path` from the configuration actually in daily use. The ADR's intent — the file is already on the same machine — is preserved; only the test for it widens.

**3. Cloud-drive drop folder + agent adopt-and-triage** *(the heart of this change)*. A **drop directory** read from `A2KAY_INBOX_DIR` — backed by whatever the user already syncs into it: **Google Drive, iCloud Drive, Taildrop, Syncthing, or `gws` email-attachment downloads.** A scheduled job (the `project_attachment.py` shape, but **interval-only**: the change bus carries only vault entity events, so a directory outside the vault has no event source to be reactive to) runs an **adopt-sweep**:
   - For each **settled** file (quiescent N seconds; skip `.part`/`.tmp`/`.icloud` placeholders), **content-hash-dedup** (sync conflict-copies are certain), re-impose the `_attach` sanitize/allowlist/size-cap, and **emit an audit entry**. The source file is **never deleted or moved** — the folder is synced, so consuming a file there would propagate the deletion to the user's phone; idempotence comes from the hash.
   - Create a **quarantined `inbox_file` entity** (`status: unlinked` — the ontology has no `k_status` field) that carries the bytes as an attachment — **never auto-attach to a real entity** (that is both the security hole and the wrong-link hazard).
   - **The agent triages, not the sweep.** On the next session, an active-context / `intro` enricher surfaces unlinked inbox files: *"3 new files arrived in your drop folder since we last talked — a PDF `KDL-panel.pdf`, a photo, and a `.vcf`. Want to categorize them?"* The user answers conversationally ("the PDF is Robin's lab result for 122"), and the agent links the inbox-file into the right entity and clears `unlinked`. `validate_vault` also reports unlinked inbox files, so the drop folder can never silently rot into a second forgotten inbox.

   This is the one transport that works **identically** local, remote, and mobile — you drop a file into a Drive/iCloud folder from any device, and a2kay adopts it server-side with no protocol involvement and no per-upload re-auth (the cloud OAuth, if any, is one-time).

**4. In-chat widget — FastMCP `FileUpload` MCP-App** *(phase 2 — OUT OF SCOPE for this change)*. For claude.ai / Desktop / mobile, wire FastMCP's `FileUpload` provider: a native drag-and-drop widget whose upload rides the reused session auth and stays off the model context, ≤10 MB (covers lab PDFs, photos, contracts, decks). Its app-only `store_files` tool feeds the same `_attach` flow. >10 MB irreplaceables (genome, calls) stay on the drop-folder path.

**5. Web sources — guarded server-fetch-URL** *(phase 3 — OUT OF SCOPE for this change)*. A `file_url` param the server fetches, with SSRF guards (https-only; block private/link-local/metadata ranges post-DNS-resolution and on every redirect; size + timeout caps).

**6. Always store the original.** No "extract-and-discard" path — the statement/evidence model derives `basis` from the strongest *linked evidence entity*, so a discarded original permanently caps extraction at `asserted`. The only non-store case is a web source whose canonical copy is a URL.

**7. Prerequisite bug fixes** (ship first; independent of transport): `_attach` appends attachments with no dedup → a re-run poisons the entity with `ambiguous_attachment`; fix **upsert-by-name**. And the size cap runs *after* bytes are in memory → the `file_path` branch must `stat()` first. Also **raise the store cap from 100 MiB to 1 GiB**: the motivating targets above (genome VCFs, 155 MB call recordings) exceed the current cap and would be rejected at adopt time. The 1 MiB outbound wire ceiling is untouched.

## Capabilities

### New Capabilities
- `attachment-inbox`: the drop-directory adopt-sweep — `A2KAY_INBOX_DIR` config, settle-detection, content-hash dedup, quarantined `inbox_file` entity (`status: unlinked`), audit on adopt, never deleting the source, and the agent-facing triage surface (an `intro` section + `validate_vault` reporting of unlinked inbox files). Backing transports (Google Drive / iCloud / Taildrop / Syncthing / gws) are configuration, not code.

### Modified Capabilities
- `entity-attachments`: remove the public inline `file: bytes` ingress; add `file_path` (is_file + stat-cap before read); fix `_attach` to upsert-by-name (dedup); raise the store cap; make "store the original" the invariant.
- `mcp-surface`: gate `file_path` to same-host servers via schema absence; assert no inline byte param remains on any MCP tool schema; the thirteen-tool set is unchanged.

## Impact

- **Code:** `routers/entity.py` (drop `file: bytes`; add `file_path`), `routers/_entity_attachments.py` (`_attach` upsert-by-name, stat-before-read helper, cap raise), `serve.py` + `fastmcp_server.py` (thread `same_host`; per-bind `__signature__` so `file_path` is schema-absent off-host), a new `adopt_inbox` bootstrap job + `BOOTSTRAP_JOB_NAMES`, an `inbox_file` kernel-pack kind, an `inbox` section on `intro` (`routers/meta.py`, `responses.py`, `services/discovery.py`), an `unlinked_inbox` finding in `graph.validate_vault`.
- **Ontology:** new `inbox_file` kind (quarantine, `status: unlinked`).
- **Deps:** none.
- **ADRs:** implements and is governed by [[0034-attachment-ingestion-mode-matched-widget-first]] and **amends its clause ①** (stdio-only → same-host, because the owner-bridge shipped after it); amends [[0033-rent-leaf-converters-own-projection]] (removes the inline-bytes ingress it had preserved). Projection orchestration (0033) is unchanged.
- **Sequencing / phasing:** **This change = Phase 1 = §1, §2, §3, §6, §7.** Phase 2 = §4 the widget, a separate change after the CLI PoC + end-to-end widget↔a2kay validation gates in ADR 0034. Phase 3 = §5 URL-fetch, a separate change deferred until a web-source need bites.
- **Backlog:** resolves "No path-based attachment upload for the local operator" in `docs/backlog.md`.
