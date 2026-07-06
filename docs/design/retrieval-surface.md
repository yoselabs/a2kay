# a2kay — Retrieval Surface: Design & Client-Consumption Matrix

**Status:** Implemented (surface-hardening, 2026-07-05) · **Date persisted:** 2026-07-06
**Purpose:** Capture the *rationale* behind a2kay's read/retrieval surface — how MCP
clients actually consume results, why large media leaves by a link rather than as
bytes, and how a2kay models a resource handle without an a2kit protocol hook. The
normative contracts live in the `resource-retrieval` and `entity-attachments`
specs; this record holds the client-matrix and the *why* those specs don't carry.

---

## 0. How to read this / scope

- Load-bearing decisions use **Decision · How · Why · Rejected (and why)**, so a
  reviewer can attack the reasoning, not just the conclusion.
- **In scope:** how an agent *retrieves* content from a2kay over MCP — text bodies,
  small binaries, and large media (the 155 MB call recording is the stress case).
- **Out of scope:** projection/conversion of attachment bodies (that is
  `attachment-projection` / ADR 0033); the read-side `meta` enricher seam and the
  self-correcting error contract (co-shipped in surface-hardening, speced in
  `read-enrichers` / `self-correcting-errors`) are referenced only where they bound
  the retrieval path.

---

## 1. The client-consumption matrix (the grounding research)

The surface is shaped by *what Claude clients actually do* with each result kind,
not by what the MCP protocol permits. The load-bearing facts (R142 client-matrix
spike, confirmed against shipped client behavior):

| Result kind | How a Claude client consumes it | Consequence for a2kay |
|---|---|---|
| **Tool-result text** | Inlined into the model context directly | KB markdown bodies ride `read`/`search` as plain text — the common path, always works |
| **Tool-result binary (base64)** | Inlined — counts fully against context/wire | A 155 MB wav base64'd over the wire is the anti-pattern; must be prevented, not merely discouraged |
| **MCP `Resource` / `ResourceLink`** | **Minority-consumed** — most clients do *not* auto-fetch a link; the user/agent must explicitly act on it | A bare link is a dead end unless a2kay ships an explicit tool the agent calls to resolve it |
| **`_meta[anthropic/maxResultSizeChars]`** | A hint letting the client *truncate* an oversized inline text result rather than drop it | A display nicety for very large text bodies — safety-irrelevant |

**The two conclusions that drive the surface:**

1. **No client auto-fetches a link.** So a resource_link alone cannot deliver
   bytes — a2kay must also expose an explicit `fetch_resource(uri)` tool the agent
   calls. The link is the *handle*; the tool is the *retrieval*.
2. **Large media must leave by link, small content inline.** Text and small
   binaries inline cleanly; large binaries must never cross the wire as bytes.
   That draws a hard line — the **1 MiB wire ceiling** — with the resource_link as
   the durable handle for everything above it.

---

## 2. Load-bearing decisions (the shipped surface)

### D1 — A large attachment leaves as a resource_link, not bytes

- **Decision.** `download(format="link")` returns a **resource_link**
  (`{uri, name, media_type, size}`, no bytes); `format="bytes"` returns bytes only
  under the ceiling (D3).
- **How.** The uri scheme is **`kay://attachment/{type}/{id}/{name}`** — parallel
  to the existing `kay://entity/{type}/{id}` resource template, built on the same
  `(type, id, name)` key `download` already resolves. Durable: the handle stays
  valid for later out-of-band retrieval even when the bytes are too large to cross
  the wire now.
- **Why.** A durable handle decouples *addressing* an attachment from *transferring*
  it — the precondition for both `fetch_resource` (D2) and a future served,
  out-of-band retrieval path, with no wire change to either.
- **Rejected.** Emitting a real MCP protocol `ResourceLink` — a2kit 0.49.2 has no
  hook for it (§3), and no client auto-fetches links anyway (§1), so the explicit
  `fetch_resource` tool is required regardless. Modeling the link as a plain a2kay
  response type costs nothing and avoids an a2kit dependency.

### D2 — `fetch_resource(uri)` is the explicit resolver the agent calls

- **Decision.** One additive MCP tool, `fetch_resource(*, uri)`, resolves a
  `kay://attachment/...` uri to its bytes (under the ceiling).
- **How.** It parses the uri and runs the **same** attachment-select +
  `resolve_within(vault)` boundary check + ceiling as `download` — one code path,
  one boundary check. Attachment-only this change (not `kay://entity/...`, which is
  already the `read` verb + entity resource).
- **Why.** Because §1 fact 1: a link is inert without a tool to resolve it. This is
  the tool. It makes the frozen agent surface eleven → twelve (additive only).
- **Rejected.** A separate retrieval router — over-structure for one verb that
  shares EntityRouter's vault/graph/attachment helpers.

### D3 — The 1 MiB wire ceiling at a single byte-emitting choke point

- **Decision.** No attachment over **1 MiB** ever crosses the MCP wire, enforced at
  the one point where bytes are emitted, covering both `download(format="bytes")`
  and `fetch_resource`.
- **How.** A shared `_bytes_or_refuse(bin_path, …)` in the attachment helpers: the
  ceiling is checked **stat-authoritative** (`bin_path.stat().st_size`, not a
  mutable stored frontmatter `size` — a safety limit must not trust an
  out-of-band-editable field). Over the ceiling it raises `AttachmentTooLargeError`
  (`kind="policy"`) whose `details` carry `{reason, size, limit, uri, hint→format=link}`.
- **Why.** A base64 155 MB wav over the wire is the exact failure being closed. A
  ceiling at the choke point makes it structurally impossible, and the typed
  refusal points the agent at the link + (future) served retrieval.
- **Rejected.** A per-verb size check — duplicated logic, and the second copy is
  where the ceiling silently drifts. One choke point, one limit
  (`WIRE_BYTES_LIMIT`, sited next to the 100 MiB store cap so the two limits'
  relationship is legible).

### D4 — The read surface it sits in (co-shipped, referenced)

Retrieval ships alongside two other read-surface hardenings; they bound the same
agent-facing path and are recorded normatively in their own specs:

- **Self-correcting errors** (`self-correcting-errors`): every wrong-input typed
  error carries its valid set in `details` (unknown type → registered types;
  unknown filter field → allowed fields; bad format → allowed formats), so the
  agent corrects from the error without a second round-trip. **No `describe` on
  MCP** — `intro` prescribes *when*, the CLI `describe` carries fields, and these
  errors self-correct; that division is deliberate.
- **Read-enricher seam** (`read-enrichers`): a first-party, read-only, field-keyed
  pipeline populates a stable `meta` envelope on `read`. It is the seam
  `attachment-projection` attaches its projection-status enricher to. Enrichers are
  package code only (vault plugins would be RCE) and may not mutate.

---

## 3. The a2kit substrate constraint (and how a2kay models around it)

**Confirmed in a2kit 0.49.2 source:** a2kit exposes **no hook** for a verb to
attach an MCP-result `_meta` (`anthropic/maxResultSizeChars`) or to emit a protocol
`ResourceLink`. Its `_meta` is an unrelated internal-descriptor concept.

Consequence: both the resource handle and the size hint must be modeled **inside
a2kay's own response models**, not via MCP protocol types.

- **resource_link** → a plain a2kay pydantic model on `DownloadResult.link`
  (D1). Fully within a2kay's control; no a2kit change needed. **Done.**
- **`_meta[anthropic/maxResultSizeChars]` inline-text hint** → **deferred.**
  Achieving it (so a very large text body is client-truncated rather than dropped)
  needs an a2kit substrate change: a per-result `_meta` emit seam threaded into the
  FastMCP tool-result envelope. Logged as an a2kit follow-up (backlog). The
  intended value is a conservative cap (≈500k chars) — but it is a **display
  nicety, not a safety control**: `read` returns the body as a normal string,
  truncation would be display-only (never data loss — the file is always
  re-readable), and retrieval safety (the 1 MiB binary ceiling + the link) is fully
  met without it.

---

## 4. Deferred / follow-ups

- **Served retrieval of >1 MiB binaries** (the 155 MB wav path). The resource_link
  is a durable handle; actually *streaming* those bytes out-of-band is its own
  security-reviewed change — served-token-URL first, truly-internet-public later.
  Over-ceiling `fetch_resource` refuses with a pointer; it does not stream. Because
  the link is stable, that change needs no wire change here. (backlog: `format=link`
  served retrieval)
- **The a2kit `_meta` emit hook** (§3) — do it in the a2kit dev context. (backlog)

---

## References

- Specs (normative): `resource-retrieval`, `entity-attachments`,
  `self-correcting-errors`, `read-enrichers`, `mcp-surface`.
- ADR 0033 (rent leaf converters, own projection) — the *converter* matrix sibling
  to this *retrieval* matrix.
- Archived change: `openspec/changes/archive/2026-07-05-surface-hardening/`.
