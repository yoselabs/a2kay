---
id: 0074
title: Several reads are one read call with refs; each ref its own result, read as a single read of it
statement: read takes refs (up to 20), each a ref or an object with its own options; options beside refs are defaults, an item's own win; each ref has its own result, in order; a bad ref refuses only itself.
concerns: [mcp-surface, entity-crud]
status: accepted
decided_by: owner
updated: 2026-11-08
---

# 0074 — Several reads are one read call with refs; each ref its own result, read as a single read of it

## Context

ADR 0070 gave `update` and `delete` a list form and ADR 0071 gave `find` one; `read` was left for its own ticket
(a2kay-3git). An agent that holds ten refs (the hits of a find, the links of an entity) reads them with ten calls:
ten round trips, each carrying its own model turn. The owner asked for it: "support to read multiple refs".

## Decision

1. **A list form on `read`, as on the writes and `find`.** `read(refs=[…])`; the tool list stays eight tools.
2. **An item is a ref string, or an object** `{ref, section, aspect, outline, sensitive}`: a single read's arguments. A
   plain string is the same as `{ref: …}`. An argument no single read takes (an `attach`, a `colour`) is refused on that
   item. An item runs as the ordinary `read`, so every rule of the single call holds for it: the 12 KB lead and
   outline, a `~part` version for a part read or an outline, `unknown_section` with the ids that exist, an outline refused
   beside a section.
3. **The call's other values are every item's default; the item's wins** (whole argument, as in ADR 0070 §3). Empty
   values (null, "", [], {}) beside `refs` are no default, and an `outline` left false is none; this is decided once, at
   the verb. A `ref` beside `refs` refuses the call (an empty `ref` is no `ref`); `read` with neither is refused.
4. **Not all-or-nothing.** Each ref gets its `EntityRead` or an `ItemRefusal` (`code`, `message`, `hint`, and the
   `details` the single call's refusal carries, such as `allowed` of an unknown section), in the order sent. An unknown
   ref, a malformed item, an unknown section, a private or restricted entity withheld: that item refuses and the rest
   are read.
5. **Call-wide faults refuse the call**: no refs, more than 20 (`MAX_REFS`: each ref is a whole read, up to 12 KB of
   body, so the cap is its own, not the 100 of `items`; the refusal says to send fewer per call), a `ref` beside
   `refs`, a default no item takes. (A ref that is neither a string nor an object is refused by the tool's schema,
   with the whole call, as for `items`.)
   **A reply budget of 200 KB** (`REPLY_BYTES`, as the client receives each result): once the results so far pass it,
   the refs left are not read; each comes back `reply_too_large` with `details` `{read, left}` and the hint to read
   them in another call or ask for a `section` or `outline`. Twenty whole bodies at the 12 KB read limit fit; `section="*"`
   of long documents is what trips it.
   **No cross-item consistency**: the refs are read one after another, with a turn of the loop between them, and no
   snapshot; a write that lands between two refs is visible to the later ones.
6. **Sensitivity is each ref's own.** A `sensitive` default beside `refs` is every item's, evaluated per item as for
   `find` (ADR 0071 §10): a private or restricted entity without an opt-in is withheld exactly as a single read withholds
   it (`private_withheld`, `restricted`, no content), with its own item result.
   **The owner is asked once.** A restricted opt-in asks per ref that needs it, at most three times in a call (a fourth
   and later ref is refused `consent_limit`, unasked), and after the first `consent_declined` or `consent_unavailable`
   the rest of the call is refused with that same code, unasked: a "no" is not asked again.
   **The audit records the worst consent of the call** (declined over user over agent), not the last: an approval after a
   refusal does not hide it.
   **Audit rows, as the code does them**: the ref reads are nested verb calls, so they join the call (one trace, one
   exposure record) and each emits its own `entity.read` row; the batch emits one more, last, naming `refs`. The call's
   row lists every ref exposed, at its level, with the consent. A ref's own row carries the exposure so far, so a later
   row repeats an earlier one's refs: read the call's row for the whole, a ref's row for when it was read. A test pins it.
7. **The reply** carries no warnings to hoist (a read has none); the lean wire drops empty fields at any depth, so a
   result is what a single read returns, and a batch reply of ten is ten reads' bytes plus a few for the list.
8. **The jobs ctx** answers `ctx.read(refs=…)` with a `ReadBatchResult` in both backends (the spoke result is
   rehydrated by its `results` key; `tests/services/jobs/test_loopback_ctx.py` pins it). `JobCtx`, the Protocol every
   test double satisfies, keeps its single-ref `read`; both real contexts take `refs`. `read` takes no local file, so the
   off-host guard (`_LOCAL_PATH_VERBS`) has nothing to withhold or refuse; a test pins that an item's `attach` is refused
   as no item's argument on both bindings.
9. **Batch guidance belongs to the verbs:** create/update/delete describe `items`, find describes `queries`, and read describes `refs`.
   The overview discovers capabilities without repeating every verb's arguments (ADR 0068); its 2,050-character ceiling stands.
10. **The tool-list budget does not move**: it stays 13,978 B, and the list is 13,976 B (-2). `read` grows by 250 B (the
    `refs` argument, `ref` now optional, and one sentence). It is paid for in two places: the description's own
    wording (`read` says "Past 12 KB the body is its opening and an outline", "A part read has a `~part` version",
    "*" is everything: -26 B), and a lossless rewrite of every tool's schema: `"additionalProperties": true`, JSON
    Schema's own default on a free-form object, is left out as `"default": null` is (a2kay-6x01.1), -252 B on
    `create`, `update`, `delete` and `find`. Every tool's own arguments stay closed (`additionalProperties: false`), a test
    pins it and that free-form objects still take any key. The cap and the budget are not in the description: an
    over-long call is refused saying so, and `reply_too_large` carries its own hint. The first screen is 2,046
    characters (2,038 before).

## Measured

Reading ten entities, in-memory client, fake models: ten `read` calls are 10 round trips, 191 B sent, 2,133 B received,
67.6 ms; one `read(refs=…)` is 1 round trip, 131 B sent, 2,156 B received, 13.2 ms. The saving is round trips (each
one a model turn and a tool result in the agent's context), not bytes.

## Rejected

- One generic multi-call: as in ADR 0070.
- A separate `read_many` tool: a ninth tool's schema and a second description of the same arguments; the list form
  is what the three other verbs took.
- A cap of 100 (as `items`) with no reply budget: 100 whole bodies are 1.2 MB, more than a client holds.
- A `refs` of plain strings only: an agent reading one section of one entity and the whole body of the next would need
  two calls; the object form costs one clause.
- Resolving a restricted `sensitive` default once for the call: as ADR 0071 §10, it needs the verb split into a
  resolved-visibility core and is left for a ticket of its own.

## History

- 2026-11-08: ADR 0068 replaces the first-screen batch reminder with focused discovery; verb descriptions retain their batch arguments.

- 2026-10-28: accepted with a2kay-3git ("support to read multiple refs"). Review fixes the same day: the owner is asked once and the
  worst consent audited, 20 refs within a 200 KB reply, the loop yields between refs, the audit rows described as built.
