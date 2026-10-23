---
id: 0071
title: Several questions are one find call with queries; each question its own result, ranked as a find of its own
statement: find takes queries (up to 10), each a find of its own; values beside it are defaults; each question gets its own page or refusal, in order, rows compact; a bad question refuses only itself.
concerns: [mcp-surface, vault-search]
status: accepted
decided_by: owner
updated: 2026-10-23
---

# 0071 — Several questions are one find call with queries; each question its own result, ranked as a find of its own

## Context

ADR 0061 and ADR 0070 gave `create`, `update` and `delete` a list form (`items`) and left `find` and `read` for their own
tickets. An agent that has five separate questions makes five `find` calls: five round trips, five copies of the same
arguments (a2kay-6x01.49).

## Decision

1. **A list form on `find`, as on the writes.** `find(queries=[…])`; the tool list stays eight tools. `find(text=[…])`
   keeps its meaning: one question in several wordings. `queries` is several questions; a question may itself carry a
   wording list.
2. **A question is a single find's arguments** (`text`, `type`, `parent`, `where`, `limit`, `rows`, `sensitive`, …) and
   must carry `text`: a question is words to look for. A question runs as the ordinary `find`, so every rule of the
   single call holds for it, and its ranking, total, `semantic`, `withheld` and `filter` are the single call's. A test
   asserts each page equals the single find's page.
3. **The call's other values are every question's default; the question's wins** (whole argument). `rows` is compact
   unless the call or the question says `full`. `text` and `cursor` beside `queries` refuse the call: a question's words are
   its own, and a cursor pages one question.
4. **Not all-or-nothing.** Each question gets its `FindPage` or an `ItemRefusal` (`code`, `message`, `hint`, `details`),
   in the order sent: a blank or missing `text`, an unknown argument, an unknown kind, field or value, or an index still
   building refuses that question and the rest are answered. (A question that is not an object is refused by the tool's
   schema, with the whole call, as for `items`.)
5. **Call-wide faults refuse the call**: no questions, more than 10, a `text` or `cursor` beside them, a default no question
   takes. The cap is small because each question runs the whole pipeline.
6. **Sequential, not concurrent.** The questions run one after another on the verb's own path (async, the embedding
   in a thread, nothing blocks the loop). Measured on fake models, 60 entities, five questions: five calls 28.3 ms,
   one call of five 26.9 ms, the five run with `asyncio.gather` 27.0 ms. The saving is round trips and repeated
   arguments, not CPU; concurrency buys nothing and would race the shared index and embedder.
7. **The jobs ctx** answers `ctx.graph.query(queries=…)` with a `FindBatchResult` in both backends (the spoke result
   is rehydrated by its `results` key); `tests/services/jobs/test_loopback_ctx.py` pins it. `find` takes no local file, so
   the off-host guard (`_LOCAL_PATH_VERBS`) is not affected.
8. **The first intro** says once that create, update, delete take items and find takes queries (`NEXT`: +69 B). The first
   screen's ceiling (`_CEILING`, ADR 0068) moves from 2,050 to 2,102 characters, what the line needs (2,101 measured on
   the fixture, from 2,032), no slack: the only raise, asked for by the owner.
9. **The tool-list budget moves from 13,766 B to 13,992 B** (+226 B: the `queries` argument, `rows` now optional so a
   call's own `rows` can be told from none, and one sentence of description), no slack. The third raise.

## Rejected

- One generic multi-call: as in ADR 0070.
- Concurrent questions: see 6.
- `rows` defaulting to compact for a single find: it would change every existing caller; only the batch is compact.
- A question without `text` (a list by kind): the structured finds are one call each; a batch of questions is a batch
  of searches, and the missing `text` is nearly always a mistake.

## History

- 2026-10-23: accepted with a2kay-6x01.49. `read(refs=[…])` is left for its own ticket.
