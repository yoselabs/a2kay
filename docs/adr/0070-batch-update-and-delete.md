---
id: 0070
title: Many updates or deletes are one update or delete call with items; each item its own result; one commit
statement: update and delete take items (up to 100), each its own ref, version and arguments; values beside items default every item; one commit; a bad or stale item refuses only itself.
concerns: [mcp-surface, entity-crud]
status: accepted
decided_by: owner
updated: 2026-10-23
---

# 0070 — Many updates or deletes are one update or delete call with items; each item its own result; one commit

## Context

ADR 0061 gave `create` a list form. The round-2 agent still made five tiny `update` calls to re-attribute five
observations (a2kay-wl94.21). The ticket asked whether many requests are one generic multi-call verb or a list form
per verb.

## Decision

1. **A list form per verb, not a generic multi-call.** `update(items=[…])` and `delete(items=[…])`; the tool list
   stays eight tools. (`find` followed in ADR 0071 and `read` in ADR 0074.)
2. **Each item is a single call's arguments**: `ref` (required), `version` or `force`, and for `update` the rest
   (`title`, `parent`, `fields`, `add`, `remove`, `replace`, `body`, `edits`, `attach`, `body_file`, `transcript`). An
   argument no single call takes is refused on that item. An item runs as the ordinary verb, so every rule of the single
   call holds for it, including that an `update` without `version` may only `add` or `remove` members.
3. **The call's other values are every item's default; the item's wins** (whole argument, no key merge: a default
   `fields` is replaced by an item's own `fields`). `ref` and `version` beside `items` refuse the call: one entity's
   address and one entity's version are not a default. `force` beside `items` is every item's default.
4. **Not all-or-nothing.** Each item gets its own result (`WriteResult` / `DeleteResult`) or an `ItemRefusal` (`code`,
   `message`, `hint`, and the `details` the single call's refusal carries: `current` of a stale write, `links` of a
   blocked delete; a create batch still leaves `details` out), in the order sent. A stale `version`, an unknown ref, a link that blocks a delete or
   a malformed item refuses that item and the rest are written; an agent fixes the refused items and resends them.
   Items run in order, so a link blocker deleted earlier in the batch unblocks a later delete; a container before its
   child is refused (`has_children`).
5. **One commit.** The batch opens the store's write scope once and runs each item inside it (nested scopes join), as
   `create` does (ADR 0061 §5). Items run in the order sent; there are no `$name` references.
6. **Call-wide faults refuse the whole call before anything is written**: no items, more than 100, a `ref` or
   `version` beside `items`, an `attach` or `body_file` in an item off-host (`unknown_argument`, as for create), a default no item takes, and neither `ref` nor `items`.
7. **The tool-list budget moves from 13,312 B to 13,766 B**, what the two list forms need (13,285 B before, 13,766 B
   after: +481 B), no slack. The second raise.

## Rejected

- One generic `{verb, args}` list: it would carry every verb's schema in one tool and let a read and a delete share a
  call; a per-verb list keeps each tool's annotations (`destructiveHint`) true.
- All-or-nothing: a half-written batch cannot be rolled back without deletes, and one stale version would refuse
  ninety-nine good items (as ADR 0061 decided for create).
- A merge of `fields` keys between default and item: the item's `fields` is what it says; one rule, no surprise.

## History

- 2026-10-23: accepted with a2kay-wl94.21.
