# ADR 0030 — id-canonical links (`[[kind/id|name]]`); no export; single encapsulated experience

**Date:** 2026-07-03 (amended same day: anchor is `kind/id`, not bare id)
**Status:** Accepted
**Y-statement:** In the context of how links are stored on disk and whether the vault interoperates with external tools, facing the choice between id-canonical links with path-links generated at export, path-links on disk for OKF-tool traversal, or id-canonical links with no export at all, we decided links are stored as **`[[kind/id|name]]` — one representation, anchored on the kay:// URI tail, name as display sugar re-synced by a scan — with no OKF path-link projection and no export**, because the user wants a **single encapsulated experience** (their own graph-aware UI later, which resolves anchor→node and shows path-on-hover for free), not interop with dumb external tools; accepting that no third-party OKF tool can traverse the live vault, because path-links only ever existed to feed such tools and, with export removed, they vanish — eliminating the two-copies problem entirely and leaving one clean representation whose resolver is **exact-match and never auto-resolves ambiguity** (pending edge, ADR 0006 posture; `next_id` unnecessary — ids auto-mint on create).

## Amendment (review pass, 2026-07-03)
Bare `[[id|name]]` cannot be canonical: ids are unique per **(kind, id)**, and the real KB collides across kinds today (project 136 / research 136; project 152 / research 152). Canonical anchor is therefore **`kind/id`**; bare id is accepted and resolves only while globally unambiguous.

## Context
The OKF-adoption research concluded OKF-the-spec is low-momentum and the gravity is the *pattern* (Karpathy LLM-wiki + AGENTS.md), not the brand. With no export, OKF drops from "adoption target" to "we borrowed `index.md`/`log.md` naming."

## Rejected
- **id-canonical + path-links generated at export** — maintains a projection nothing consumes (no export wanted).
- **Path-links on disk for OKF-tool traversal** — no external tools; a graph-aware UI needs no path-links, and path-links go stale on out-of-band moves.

Full analysis: `docs/design/node-model-architecture.md` §2 D4. Identity rationale (stable-ID over path): §2 D3.
