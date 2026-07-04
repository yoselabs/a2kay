# Design — entity-attachments

## Context

The vault's real binary patterns are `0..N` raw sidecars per entity (calls: `audio.mic`/`audio.system` wavs; projects: decks + diagram pngs), unconverted. The current pipeline (`upload` → in-process `conversion.convert()` → stub) parses untrusted input in the server and `download` resolves `attachment` relative to the node with no boundary check. This change models attachments generically and safely; conversion is deferred to a sandboxed per-kind projection (a follow-up on `jobs-on-demand-args`).

## Goals

- Any entity carries `0..N` raw attachments, recorded in frontmatter, stored in the entity's own directory.
- Attach + retrieve are the write/read verbs already on the surface (`create`/`update`, `download`) — no `upload` needed on MCP.
- Every path is sanitized and confined to the vault; the download traversal is closed.
- No conversion, no new parse path — B1 is a security improvement, not a security risk.

## Decisions

### D-1 — Attachments are a generic `0..N` frontmatter list, stored under the entity's directory

An entity's frontmatter carries `attachments: [{name, media_type, size, role}]` (absent/empty = none). `role` is a free label (`source`/`supporting`/`export`), advisory in B1. The bytes live at a path **derived from the entity and recorded in the entry** — for a container entity (`{dir}/README.md`) under `{dir}/attachments/{name}`; for a leaf entity (`{stem}.md`) under a sibling `{stem}.attachments/{name}`. Recording the location in frontmatter (not inferring it) keeps download layout-agnostic and lets a later reconcile map the vault's existing sidecar conventions (the call's `audio.mic`) into this shape without changing download.

Rejected: a single `attachment` field (today's model) — cannot express the call's two wavs or a project's many files. Rejected: promoting each file to its own entity — the KB keeps them as appendages, not first-class nodes; forcing entities creates folder/id noise for diagrams and byproducts.

Generic-list vs kind-declared typed slots (`call.audio.mic`): B1 ships the **generic list**; ontology-declared typed slots are a refinement that can layer on later without breaking the generic reader. This keeps B1 small and unblocks the common case.

### D-2 — Path safety: sanitize the name, confine the storage, boundary-check the read

Two enforcement points, both in a small `core` helper:

- **On attach**: `attachment_name` is reduced to its basename (`os.path.basename`), rejecting empty, `.`/`..`, or names that still contain a separator; the payload is size-capped (`_MAX_ATTACHMENT_BYTES`) and its media type checked against an allowlist; the computed storage path is asserted to be inside the entity's directory before writing.
- **On download**: the stored `attachment`/`attachments[].name` reference is resolved and the result is asserted to be inside the **vault root** (`resolved.is_relative_to(vault)`); anything escaping raises `attachment_out_of_bounds`. This closes the current `(path.parent / attachment).resolve()` traversal, which would happily return `/etc/passwd` given a crafted stub.

Rejected: trusting the frontmatter reference (today's behavior) — out-of-band edits and imported data make it hostile input.

### D-3 — `download` is node-scoped, named, `format`-shaped

`download(kind, id, name=None, format="bytes")`: with `name`, return that attachment; without, return the sole attachment or fail `ambiguous_attachment` when there are several. `format="bytes"` returns the bytes (B1); `format="link"` is reserved and returns `not_implemented` in B1 (the served, token-scoped retrieval for large media is its own security-reviewed change — a 155 MB wav must never be base64'd through the model). Because the resolved path is vault-confined, `download` is safe to put back on MCP.

### D-4 — Additive to the old pipeline; conversion untouched

B1 does **not** remove `upload`, does not touch `conversion.convert()`, and does not alter the `attachment-pipeline` conversion requirements. The old CLI-only `upload`→convert→stub path keeps working as-is; the new raw-attachment path is what agents use over MCP. The projection follow-up (on `jobs-on-demand-args`) later moves conversion into a sandboxed per-kind job, removes `upload`, and reworks `attachment-pipeline`. Keeping B1 additive means it can ship and be observed without a big destructive delta, and the in-process parse — a pre-existing risk on a CLI-only verb — is addressed by that follow-up, not widened here.

## Surface

`download` rejoins MCP; the frozen invariant becomes eleven: `{create, update, delete, move, read, search, query, validate_vault, sync, intro, download}`. `create`/`update` gain optional `file`/`attachment_name` (no new tools). The `mcp-surface` test is updated to the eleven.

## Risks

- **Leaf-entity attachment layout** (`{stem}.attachments/`) is a new convention; kept simple and recorded in frontmatter so it is discoverable and reconcilable.
- **Media-type allowlist too strict**: starts permissive for the KB's real types (audio, pdf, office docs, images, text) and is a single list to widen.
- **Two coexisting attachment mechanisms** (old `upload` stub vs new raw list) until the projection change: acceptable and temporary; they do not conflict (different frontmatter, different verbs), and B2 unifies them.
