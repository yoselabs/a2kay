## Why

Getting a binary *into* the vault is broken and, worse, silently corrupting. `entity_create/update(file: bytes)` takes inline bytes over the MCP wire, but an LLM caller cannot hand over raw bytes — and passing a **path string** to that `bytes` param gets it UTF-8-encoded and written as the file's *content* (a real bug we hit repeatedly). Every binary in the K→vault migration (health PDFs, genome VCFs, decks, photos, 155 MB call recordings) had to be **hand-copied** into the entity's `.attachments/` directory as a workaround.

Four research passes settled the landscape (see `docs/adr/0034-attachment-ingestion-mode-matched-widget-first.md` and `scratchpad/mcp-*` findings):

- **MCP has no native file-upload primitive.** All binary crosses the wire as base64 in JSON tool args (~10 KB practical cap; blocks PDFs). Elicitation is text-only; Resources are outbound-only. The SEP-2631 upload flow is an **unmerged draft** — nothing to build on yet.
- **No client (claude.ai / Desktop / ChatGPT / Gemini) documents handing a user-attached file's bytes to a third-party MCP server.** Chasing web-chat upload is dead capital.
- **But MCP Apps (SEP-1865, Final) changes the picture:** an in-chat widget's tool call rides the **already-authenticated session** (the sandbox CSP structurally forbids any other network path), and its arguments **bypass the model context**. **FastMCP ≥3.2 ships this turnkey as a `FileUpload` provider** — and a2kay's `fastmcp>=3.4` pin already clears it. Confirmed live on claude.ai + Desktop + **mobile**.

The conclusion (ADR 0034): there is no single ingress. **Match the mechanism to the deployment mode**, remove the inline-bytes footgun, and — crucially for how the user actually works — make a **synced cloud-drive folder (Google Drive / iCloud) a first-class drop zone the agent adopts and proactively triages.** The user's real workflow is "upload the file to a folder from my phone or desktop, then have the agent notice it and ask me what it is" — not "base64 a PDF through a chat box."

**ADR 0034 is Status: Proposed (under validation)**, so this change is **phased**: the parts that don't depend on unvalidated client behavior (path ingest, bug fixes, the drop-folder inbox) ship first; the widget path ships after its validation gates (the Claude Code CLI PoC, end-to-end widget↔a2kay).

## What Changes

**1. Remove the footgun.** Delete the inline `file: bytes` param from the public `entity_create/update` tool schema. `bytes` survives only as the internal `_attach` type. (Amends ADR 0033, which had kept `create(file=)`; the real reason is base64-through-the-model's-context — token blowup + the path-string corruption.)

**2. Local ingest — `file_path`.** Add a `file_path` param the server reads from disk itself, **registered only on stdio transport** (schema absence, not a runtime `if remote: raise`). `stat()`-cap + `is_file()` **before** reading (no 20 GB slurp, no FIFO hang). This is the Claude Code local path — the file is already on the same machine.

**3. Cloud-drive drop folder + agent adopt-and-triage** *(the heart of this change)*. A watched **drop directory** — backed by whatever the user already syncs into it: **Google Drive, iCloud Drive, Taildrop, Syncthing, or `gws` email-attachment downloads.** A change-bus job (the `project_attachment.py` reactive+backstop shape) runs an **adopt-sweep**:
   - For each **settled** file (quiescent N seconds; skip `.part`/`.tmp`/`.icloud` placeholders), **content-hash-dedup** (sync conflict-copies are certain), re-impose the `_attach` sanitize/allowlist/size-cap, and **emit an audit entry**.
   - Create a **quarantined `inbox-file` entity** (`k_status: unlinked`) that carries the bytes as an attachment — **never auto-attach to a real entity** (that is both the security hole and the wrong-link hazard).
   - **The agent triages, not the sweep.** On the next session, an active-context / `intro` enricher surfaces unlinked inbox files: *"3 new files arrived in your drop folder since we last talked — a PDF `KDL-panel.pdf`, a photo, and a `.vcf`. Want to categorize them?"* The user answers conversationally ("the PDF is Robin's lab result for 122"), and the agent links the inbox-file into the right entity and clears `unlinked`. `validate_vault` also reports unlinked inbox files, so the drop folder can never silently rot into a second forgotten inbox.

   This is the one transport that works **identically** local, remote, and mobile — you drop a file into a Drive/iCloud folder from any device, and a2kay adopts it server-side with no protocol involvement and no per-upload re-auth (the cloud OAuth, if any, is one-time).

**4. In-chat widget — FastMCP `FileUpload` MCP-App** *(phase 2, after validation)*. For claude.ai / Desktop / mobile, wire FastMCP's `FileUpload` provider: a native drag-and-drop widget whose upload rides the reused session auth and stays off the model context, ≤10 MB (covers lab PDFs, photos, contracts, decks). Its app-only `store_files` tool feeds the same `_attach` flow. >10 MB irreplaceables (genome, calls) stay on the drop-folder path.

**5. Web sources — guarded server-fetch-URL** *(phase 3, when it bites)*. A `file_url` param the server fetches, with SSRF guards (https-only; block private/link-local/metadata ranges post-DNS-resolution and on every redirect; size + timeout caps).

**6. Always store the original.** No "extract-and-discard" path — the statement/evidence model derives `basis` from the strongest *linked evidence entity*, so a discarded original permanently caps extraction at `asserted`. The only non-store case is a web source whose canonical copy is a URL.

**7. Prerequisite bug fixes** (ship first; independent of transport): `_attach` appends attachments with no dedup → a re-run poisons the entity with `ambiguous_attachment`; fix **upsert-by-name**. And the size cap runs *after* bytes are in memory → the `file_path` branch must `stat()` first.

## Capabilities

### New Capabilities
- `attachment-inbox`: the watched drop-directory adopt-sweep — settle-detection, content-hash dedup, quarantined `inbox-file` entity (`k_status: unlinked`), audit on adopt, and the agent-facing triage surface (active-context / `intro` enricher + `validate_vault` reporting of unlinked inbox files). Backing transports (Google Drive / iCloud / Taildrop / Syncthing / gws) are configuration, not code.

### Modified Capabilities
- `entity-attachments`: remove the public inline `file: bytes` ingress; add stdio-gated `file_path` (stat-cap + is_file before read); fix `_attach` to upsert-by-name (dedup); make "store the original" the invariant. Adds the FastMCP `FileUpload` provider as the widget ingress (phase 2).
- `mcp-surface`: register the `FileUpload` MCP-App widget/provider; gate `file_path` to the stdio surface via schema absence; keep the widget's `store_files` app-only (LLM-invisible).

## Impact

- **Code:** `routers/entity.py` (drop `file: bytes` from the public verbs; add `file_path` on stdio), `routers/_entity_attachments.py` (`_attach` upsert-by-name + stat-before-read), a new adopt-sweep job (mirrors `.a2kay/jobs/project_attachment.py`), the FastMCP `FileUpload` provider wiring, an `inbox-file` bootstrap kind, an active-context/`intro` enricher for unlinked inbox files, a guarded URL-fetch helper.
- **Ontology:** new `inbox-file` kind (quarantine, `k_status: unlinked`).
- **Deps:** none — FastMCP `FileUpload` is already within the pinned range.
- **ADRs:** implements and is governed by [[0034-attachment-ingestion-mode-matched-widget-first]]; amends [[0033-rent-leaf-converters-own-projection]] (removes the inline-bytes ingress it had preserved). Projection orchestration (0033) is unchanged.
- **Sequencing / phasing:** Phase 1 = §1, §2, §3, §6, §7 (buildable now). Phase 2 = §4 the widget (after the CLI PoC + end-to-end widget↔a2kay validation gates in ADR 0034). Phase 3 = §5 URL-fetch (deferred until a web-source need bites).
- **Backlog:** resolves "No path-based attachment upload for the local operator" in `docs/backlog.md`.
