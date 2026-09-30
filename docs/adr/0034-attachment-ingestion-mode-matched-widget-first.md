# ADR 0034 — Attachment ingestion: mode-matched, widget-first for remote

**Date:** 2026-07-15
**Amended by:** ADR 0041 (2026-09-30) — the original is always stored and committed: text as git content, binary through git LFS.
**Status:** Proposed — strategy under validation (NOT yet accepted; see "What we're testing")
**Y-statement:** In the context of getting binary attachments (lab PDFs, photos, genome VCFs, decks, contracts, call recordings) *into* the vault across every deployment mode A2K runs in — local stdio under Claude Code today, possibly remote on a home VPS reached from claude.ai / Desktop / mobile later — and facing the choice between inline `bytes` over the wire, a local `file_path` the server reads, a server-fetched URL, an OAuth'd cloud-storage connector, and an in-chat MCP-App upload widget, we **provisionally** decided **there is no single ingress: match the mechanism to the deployment mode — `file_path` locally, the FastMCP `FileUpload` MCP-App widget for claude.ai/Desktop/mobile (≤10 MB), a drop-directory adopt-sweep for >10 MB irreplaceables, and a guarded server-fetch-URL for web sources — while always storing the original and removing the inline-`bytes` public ingress entirely**, because MCP has no native file-upload primitive (all four client vendors confirm no documented byte-transfer to a third-party server), inline bytes through the model context is a token-blowup *and* a silent path-string-corruption footgun, the MCP-Apps standard (SEP-1865, Final) routes widget tool calls through the already-authenticated session with the sandbox CSP structurally forbidding any other network path (so auth is *reused, not re-consented*, and bytes bypass the model context), and FastMCP ≥3.2 ships this as a turnkey `FileUpload` provider a2kay's pin already clears — **but none of it is yet validated against a2kay's real server, so this ADR is a tested-forward hypothesis, not a locked contract.**

## Context

Surfaced during the K→vault migration: `entity_create/update(file: bytes)` takes inline bytes over the MCP wire. An LLM caller cannot hand over raw bytes; passing a path string silently UTF-8-encodes it and writes the literal path as the file's content (a real bug). Every binary migration hand-copied bytes into `.attachments/`.

Four research passes (protocol, clients, server-technique survey, FastMCP/MCP-Apps) established the fact base (`scratchpad/mcp-*-*.md`):

- **Protocol:** MCP (2025-11-25, released) has **no inbound file primitive**. Elicitation is text-only; Resources are outbound-only. SEP-2631 ("File Objects and Transfer", presigned-URL flow) is an **unmerged draft** — not shippable.
- **Clients:** claude.ai / Claude Desktop / ChatGPT connectors / Gemini custom MCP document **no** way to hand a user-attached file's bytes to a third-party MCP server. Chasing web-chat upload is dead capital until SEP-2631 lands.
- **MCP Apps (SEP-1865, Final):** widget tool calls route App→Host→server through the **already-authenticated session**; the mandatory sandbox CSP (`connect-src 'none'`) leaves the iframe **no independent network path** — auth-reuse is enforced, not conventional. Args go host→server, **bypassing the model context**.
- **FastMCP:** shipped MCP Apps in **v3.2.0 (2026-03-30)** with a purpose-built **`FileUpload` provider** — drag-and-drop widget, `store_files` (app-only / LLM-invisible), session-scoped storage, auth hooks, **10 MB** default cap. a2kay's `fastmcp>=3.4` pin already clears it — no dependency bump.
- **Client support:** MCP Apps launched on **claude.ai (web) + Claude Desktop + mobile** 2026-01-26 (Anthropic-backed, all tiers). **Claude Code CLI support is unconfirmed** (a terminal has no iframe host).
- **Real-world servers:** OAuth-to-cloud-storage dominates SaaS connectors (overkill for single-user); server-fetch-URL is the riskiest (real SSRF CVE in MS MarkItDown); local-path dominates stdio servers (what a2kay already does internally in `project_attachment.py`).

## Decision detail (the mode-matched map)

```
STORE the original always · disposition = {evidence-attachment (default) | url-reference (web)}
────────────────────────────────────────────────────────────────────────────────────────────
① same-host caller              → file_path : server reads a local path
   (stdio OR a loopback bind)       (stat()-cap + is_file() BEFORE read; registered only when
                                    same-host, via schema absence, not a runtime
                                    `if remote: raise`) — AMENDED, see below
② claude.ai / Desktop / mobile  → FastMCP FileUpload MCP-App widget (≤10 MB)
                                    reused session auth; bytes off the model context — the
                                    native mobile "results arrived → file it" flow
③ >10 MB irreplaceables         → drop-directory adopt-sweep (filesystem / Drive-backed /
   (genome VCF, 155 MB calls)      Taildrop); calls keep their own pipeline (ADR 0033)
④ web sources                   → guarded server-fetch-URL (https-only; block private/
                                    link-local/metadata ranges post-DNS + on every redirect;
                                    size + timeout caps)
⑤ remove public `file: bytes`   → the footgun ingress deleted from the tool schema; `bytes`
                                    stays only as the internal `_attach` type; keep the
                                    widget's app-only `store_files`
```

**Always-store-original (not "extract-and-discard"):** the statement/evidence model derives `basis` (`asserted < corroborated < documented`) from the strongest *linked evidence entity*. A `k_source: file` tag is an unverifiable string, not evidence — discarding the original permanently caps extraction at `asserted` and leaves reactive re-verification nothing to attach. Storage is free; `project()` already turns a stored original into a readable body (and returns a `lost` list, so extraction is often `partial`). The only genuine non-store case is a web source whose canonical copy is a URL.

**Drop-dir adopt-sweep is a small system, not a convention:** a change-bus job (the `project_attachment.py` reactive+backstop shape) that, per **settled** file (quiescent N seconds; skip `.part`/`.tmp`/`.icloud`), **content-hash-dedups**, re-imposes the `_attach` sanitize/allowlist/size-cap, **emits audit**, and creates a **quarantined inbox-file entity** (`k_status: unlinked`) — never auto-attaching to a real entity (that is both the security hole and the wrong-link hazard). Linking to real entities stays conversational; `validate_vault`/intro nags on unlinked so the drop-dir cannot silently rot into a second inbox.

**Two prerequisite bug-fixes** (independent of transport, ship before any ingest path): `_attach` appends attachments with no dedup → a re-run poisons entities with `ambiguous_attachment`; fix **upsert-by-name**. And `_attach` checks size *after* bytes are in memory → the `file_path` branch must `stat()`-cap first.

**Amends ADR 0033**, which deleted the `upload` verb "superseded by `create(file=)`". This narrows that: `create(file=)` as an *inline-bytes public arg* is itself removed — the real reason is base64-through-the-model's-context (token blowup + path-string corruption), an agent-facing footgun. The projection orchestration ADR 0033 established is unchanged; only the byte-ingress surface changes.

## Amendments (from implementation)

**Clause ① — "stdio only" → same-host** (shipped by `attachment-ingestion`, 2026-07-22).
This ADR predates the owner-bridge, which made the primary local deployment one
long-lived `a2kay serve --transport http` daemon on `127.0.0.1:8000` with N sessions
attached — same filesystem, but not stdio. Gating `file_path` on stdio alone would have
withheld it from the exact configuration in daily use. The gate is now **stdio OR a
loopback bind**; a routable bind (`0.0.0.0`, LAN, public) still gets schema absence. The
clause's intent — *the file is already on the same machine* — is unchanged; only the test
for it widened. Implemented as a `same_host` flag threaded from `serve.build_serve_server`
into the FastMCP registration loop, which rewrites `__signature__` to omit the param.

**Store cap 100 MiB → 1 GiB.** This ADR names 155 MB call recordings and genome VCFs as
drop-directory targets under ③, but `_MAX_ATTACHMENT_BYTES` was 100 MiB — those files were
rejected at adopt time, leaving the pain unfixed for exactly the files that most need the
drop folder. One cap for both the `file_path` ingress and the sweep. `WIRE_BYTES_LIMIT`
(1 MiB) is untouched: the store cap governs what may land on disk, never what may stream.

**Three corrections to this ADR's prose,** for anyone reading it against the code: `_attach`
is a *method*, not a `bytes` type alias; attachment storage is `{dir}/attachments/` (or
`{stem}.attachments/` for a leaf), not a dotted `.attachments/`; and the quarantine flag is
a plain `status` field — there is no `k_status` in this ontology. The adopt-sweep is also
**interval-only, not "reactive+backstop"**: the change bus carries only vault entity events,
so a directory outside the vault has no event source to react to.

## What we're testing (why Status is "Proposed", not "Accepted")

This strategy is fact-grounded but **unproven in a2kay's own context**. It graduates to Accepted only after:

1. **Claude Code CLI + MCP Apps** — PoC (a throwaway FastMCP `FileUpload` server in a test config): do the tools list, does anything render, is `store_files` hidden? (Non-blocking — CLI falls back to `file_path` regardless — but nail it before building the widget path.)
2. **The widget actually works with a2kay** on claude.ai (end-to-end upload → stored attachment) — the OpenAI Apps SDK has a live OAuth-protected-`callTool` bug; confirm the Claude host path is clean.
3. **The 10 MB boundary** holds in real use (what fraction of real attachments exceed it → how load-bearing is the drop-dir tail).
4. **Drop-dir adopt-sweep** robustness (settle/dedup/quarantine/audit) on real synced files.

## Rejected

- **Keep inline `bytes` as a "tiny-file fallback"** — it is the bug's respawn point: gate `file_path` off remotely and `file: bytes` becomes the model's only visible param → it pastes a path → identical corruption on the VPS.
- **OAuth'd cloud-storage connector (Drive/S3) as the primary path** — the dominant SaaS pattern, but multi-user machinery for a single-user vault. A Drive-*backed drop folder* remains an option under ③, but building a generic cloud connector is overkill.
- **Chase web-chat upload / build presigned-URL infra now** — no client drives it until SEP-2631 merges (WG deadlines already slipped); dead capital.
- **MCP-App widget as the *only* ingress** — it caps at 10 MB and (probably) doesn't exist in the Claude Code CLI; ① and ③ cover what it can't.

Builds on [[0033-rent-leaf-converters-own-projection]] (projection orchestration) and [[0026-everything-is-a-node-registered-kinds]]. Research: `scratchpad/mcp-fileupload-protocol-clients.md`, `mcp-fileupload-server-techniques.md`, `mcp-apps-fastmcp-widgets.md`.
