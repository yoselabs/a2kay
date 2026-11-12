---
id: 0084
title: A migration that cannot decide asks the owner and finishes from the answers
statement: A migration step that cannot decide returns questions, not a silent leftover; `a2kay migrate` prints them and exits 3, and `--answers FILE` finishes the run idempotently.
concerns: [migration]
status: accepted
decided_by: owner
updated: 2026-11-12
---

# 0084 — A migration that cannot decide asks the owner and finishes from the answers

## Context

A migration used to report what it could not recover and leave it (ADR 0083 item 5: a stage name no stage has, stages it cannot
date or order). The report scrolled by, the vault was stamped as migrated, and the loss was permanent in practice. The owner
decided on 2026-11-12: a migration that cannot recover information must produce questions, an agent asks the owner, and the
migration completes with the answers.

## Decision

1. **A step asks through `Inquiry.ask(Question)`** (`a2kay_migrations/questions.py`). A `Question` has an `id`, a `ref` (the
   entity), `ask` (what is ambiguous), `options` (the allowed answers, verbatim) and `format` (what a free-text answer looks
   like). With a valid answer in hand `ask` returns it; without one it records the question as open and returns `None`, and the
   step leaves that one thing as it is. An answer that is not allowed re-opens the question and says so.
2. **A question id is derived from the data** (`stage-name:<project>:<name>`, `stage-order:<project>`,
   `stage-dates:stage/<id>`), never a counter, so a rerun asks the same question by the same id.
3. **`a2kay migrate` prints the open questions** as a YAML `questions:` list, each with `answer: null`, then the command to
   rerun, and **exits 3**: neither success (0) nor a failure (1). It also does not stamp the vault format and does not commit, so
   the vault stays one that has to be migrated. What the run could do is written; the rerun needs `--allow-dirty`.
4. **`--answers FILE`** takes the printed list with `answer` filled in, or a mapping `{id: answer}`. A blank answer is no
   answer; an id no question of the run took is said and ignored. The run is idempotent: a step reads the entities on disk, not
   what it made this run, so a rerun finishes what the first left. `--dry-run` prints the questions too and exits 0.
5. **A step asks only while the vault is before the format whose step asks** (`STAGE_FORMAT`, 11), so a finished migration never
   asks again about what the owner wrote later.
6. **The stage step is the first user.** `stage-name`: a page's stage name no stage of its project has → `create`, `drop`, or
   `map:<stage title>`. `stage-order`: a list kept in alphabetical order may have lost its order → `keep`, or the names in order
   (the project is left as it is until answered). `stage-dates`: a stage with no dates → `YYYY-MM-DD..YYYY-MM-DD` (either side
   may be blank) or `unknown`. A page naming no project with stages is still only reported.

## Consequences

- The migration is no longer one pass: a vault with open questions is partly migrated and unstamped until the answers arrive.
- Nothing here touches the MCP tool list or the intro: `migrate` is CLI-only.
- Another step adopts this by asking instead of saying "left as it is".

## Rejected

- *A questions file written into the vault:* it would be committed by the migration commit.
- *Stamping the format and keeping the questions elsewhere:* a stamped vault is read as migrated; the questions would be lost.

## History
- 2026-11-12 — accepted (a2kay-ba8o.62), amending ADR 0083 item 5.
