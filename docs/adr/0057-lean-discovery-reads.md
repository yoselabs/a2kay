---
id: 0057
title: The discovery reads have compact forms; intro takes a list of kinds; a find cursor is a held token
statement: find(rows="compact") rows are ref, title, status; read(outline=true) describes the body; intro(kinds=[…]) shares field definitions; a find page's cursor is a 13-byte token the server holds.
concerns: [server]
status: accepted
decided_by: agent
updated: 2026-11-08
---

# 0057 — The discovery reads have compact forms; intro takes a list of kinds; a cursor is deflated

## Context

The first real filing job (a2kay-6x01, 460 calls) spent most of its read bytes on discovery: finds of 6-25 KB carried a
few hundred useful bytes (ref, title, status), every question's cursor was 1.1-1.5 KB and was paid again on every page,
and learning five kinds meant five `intro(kinds=[…])` calls that each repeated the eight fields every kind inherits from
`base` and the attach shape. The tool list itself sits at its 12,288 B budget, so every new argument has to pay for itself.

## Decision

1. **`find(rows="compact")`**: each row is `ref`, `title` and `status` (the kind's own status, as the graph records it,
   default included), with `fields` when columns were asked for and `sensitivity` on a stub. No passages, related rows,
   `when`, summary or handle are computed. `type` and `id` are not sent: they are in the ref, and a job reading a compact
   page over the spoke gets them back from it (`EntityRow` reads a ref-only row). Paging, `total`, `counts` and the
   cursor are those of the full page: one query, two projections.
2. **`read(ref, outline=true)`** sends no body, fields, ancestors or links: `size` (`lines`, `chars`) and an `outline`
   of every section, its line parts when it has no heading. Its version ends `~part`,
   as after one section: the caller has not seen the body, so the version cannot carry a whole-body write. An outline
   with `section` or `aspect` is refused (`invalid_argument`, `argument: outline`).
   (Amended 2026-11-18: the argument was `digest`, and the reply carried a `sha256` of the body. It describes shape, not
   an excerpt or a hash, so it is `outline`; no job, scenario or client read the hash, and it is dropped. A write from a
   file still returns `body_sha256`, ADR 0058.)
3. **`intro(kinds=[…])`** returns `kinds`, one structure per name in its order, including a singleton.
   ADR 0068's later refinement retires the scalar selector without an alias.
   Identical field definitions are returned once, with per-kind indexes into `shared_fields`; all constraints survive.
   Related-kind identifiers remain in each contract; their discovery prose is read on their own cards.
   The old `omit_base` and `brief` switches are retired by ADR 0068.
4. **A find page's cursor is a token the server holds** (amended 2026-11-12, a2kay-6cwt.24; it was the position raw-deflated, `k3.`,
   145-220 B: the last row's title and uri, both long and unique). It is `k4.` and ten hex characters, 13 bytes; the server keeps
   the position (sort value, uri, fingerprint of the query) for its last 2,000 pages. A cursor the server does not hold, after a
   restart or once more pages have followed, is refused `cursor_expired` with the hint to ask the question again from the first
   page; one minted for another query is `cursor_mismatch`; an older `k3.` cursor is a malformed one (Article 11). The intro's
   cursors keep their stateless form (their scope names branch, purpose and revision).

## Options not taken

- Originally rejected: a separate `kinds` argument alongside `kind`, adding a "both given"
  refusal to write. `find(type=…)` already takes a string or a list; `kind` does the same.
- Keeping a question's head server-side behind a short cursor token: rejected at first for the restart (stateless won); the owner then
  said a cursor need not outlive a restart (2026-11-11), and the held cursor of item 4 is that option.
- The full version on an outline read: it would let a caller replace a body it never saw.
- A separate compact row model: `FindPage` would hold a union and every job typed on `EntityRow` would change.

## Consequences

- An agent can list a thousand entities for a few bytes each and read a long body's shape before deciding to open it.
- A page carries the cursor's cost once per page: 13 bytes for a find, and a batch of questions one a question.
- The ask notice is said once a session, keyed by the session `a2kay bridge` names (a2kay-6x01.6): not a decision with
  two answers, recorded in `CONTEXT.md` under `ask`.

## History

- 2026-11-12: item 4 amended by the agent implementing a2kay-6cwt.24, for the owner to review: the owner said a cursor need not survive a
  restart (2026-11-11); a find cursor is a held token, not a deflated position.

- 2026-11-08: owner-approved ADR 0068 retires formatting switches; batch sharing preserves the existing size budgets and complete field rules.

- 2026-10-18: accepted by the agent implementing a2kay-6x01.5, for the owner to review; the bead spelled a separate
  `kinds` argument, taken as a list in `kind` for the tool-list budget.

The owner-approved a2kay-t1dp.5 refinement (ADR 0068) replaces the old selector entirely
with nonempty `kinds` arrays and stable array results. The original rejection of a second
argument does not apply: there is one selector and no compatibility alias.
