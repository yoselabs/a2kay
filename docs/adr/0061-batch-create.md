---
id: 0061
title: Many creates are one create call with items, shared top-level values and $name back-references; one commit
statement: create takes items (up to 100), and the type, parent, fields and attach beside them are every item's default; ref_as names an item $name for the others; one write scope, so one commit; each item gets its result or its refusal.
concerns: [mcp-surface, entity-crud]
status: proposed
decided_by: agent
updated: 2026-10-18
---

# 0061 — Many creates are one create call with items, shared top-level values and $name back-references; one commit

## Context

The first real filing job (a2kay-6x01) made about 300 single creates, each repeating its parent and the fields its
siblings shared, and could not link a new observation to the source created two calls earlier without waiting for
that call's ref. Each create was also its own commit.

## Decision

1. **`create` takes `items`**, in place of `title` (an entity's own `title`, `id`, `body`, `body_file` or `transcript` beside `items` is `invalid_argument`). The tool
   list stays eight tools. An item takes a single create's arguments but `attach` (the attach guard drops `attach` off
   a remote binding's schema; an item would walk around it), plus `ref_as`. Up to 100 items: the batch holds the write
   lock while it runs.
2. **The call's own `type`, `parent`, `fields` and `attach`, beside `items`, are the defaults of every item** (a separate `defaults` parameter was the first shape and went: every batch run wrote them at the top level first, a2kay-wl94.23). An item's own value wins; an item's `null` drops a default (a
   field, or the parent). A default field applies only to the kinds that have it, so one batch can file a source and
   its observations; a shared field no item's kind has refuses the call (a typo would otherwise vanish). A default
   that names the item itself is left off it (`derived_from: ["$survey"]` is for the survey's observations).
3. **`ref_as: "x"` makes an item `$x`** in the other items' `parent`, fields and body: a whole string `"$x"`, or a link
   `[[$x]]` / `[[$x|label]]`. `$` inside other text is text. A `$name` no item is given refuses that item.
4. **Order and failure.** Items run in an order where each follows the items it names (earliest first otherwise), so
   a forward reference works. Per-item failure is isolated: a refused item refuses only the items naming it
   (`dependency_failed`, a new consumer code); items naming each other are all refused `dependency_failed`, with the
   hint to create one without the link and add it by `update`. Results come back in the order sent: each item's
   `CreateResult`, or an `ItemRefusal` (`code`, `message`, `hint`; no `details`, to keep the batch lean).
5. **One commit, per-item indexing.** The batch opens the store's write scope once and runs each item as an ordinary
   `create` inside it; nested scopes join the outer one (`WriteScope`), so history records one commit whose trailers
   name every entity. The index is still refreshed per item: name resolution, `$name` binding and the duplicate
   checks of the next item read it. Each item keeps the create fingerprint, so a resent batch returns the first
   entities (`changed: false`).
6. **The tool-list budget moves from 12,288 B to 13,312 B** (the batch costs about 540 B). The first raise; trimming
   another tool's description by that much would have cost its meaning.

## Consequences

- Batching other writes needs no new primitive: open `store.write()` (or `WriteScope.batch`) around the loop. The
  projection job writes one commit per attachment because each `write_projection` is its own spoke call; a batch
  verb for it is that loop on the server side.
- Audit keeps one row per item create beside the batch's own.
- A change event is published per item as it lands, before the batch's commit; a reactive job's write waits on the
  write lock the batch holds.

## Rejected

- A ninth tool `create_many`: a simpler single-create schema, but a second tool for one act, and the ticket asked for
  `create(items=…)`.
- Refusing the whole batch on any item's failure (all-or-nothing): files are truth and a half-written batch cannot be
  rolled back without deletes; an agent fixes the refused items and resends them, the written ones deduplicate.
- Requiring items in dependency order: a forward reference is common when filing a meeting top-down, and a sort is cheap.
- Applying every default field to every item: a mixed batch (a source and its observations) would need nulls on
  every item of the other kind.
- One index pass for the whole batch: the next item's names and `$name` bind against what the last one wrote.

## History

- 2026-10-18: proposed with a2kay-6x01.2 (batch writes).
- 2026-10-21: `defaults` removed; the top-level type, parent, fields and attach are the defaults (a2kay-wl94.23).
