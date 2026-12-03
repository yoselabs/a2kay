---
id: 0087
title: A split cuts one recording into one conversation per call
statement: The owner verb `entity split` (not MCP) cuts a transcript at cut points into the original (first part) and new conversations; audio stays whole on part one; a record keeps the original file hash.
concerns: [ontology, server, jobs]
status: accepted
decided_by: owner
updated: 2026-11-17
---

# 0087 — A split cuts one recording into one conversation per call

## Context

A recording sometimes holds several calls (the owner forgot to pause the recorder). `write-call-minutes` asks "one call or several?"
(ADR 0086, `split` question) and answering `split` leaves the conversation blocked. This ADR is the verb that ends the block
(a2kay-ba8o.65). Sensitivity is whole-entity only, so cutting also isolates confidential content in a call of its own.

## Decision

1. **The verb is `entity split`**: `ref`, `version`, `parts` (each `{at, title, projects, people, companies, thread}`), `validate_only`.
   CLI and `api` surfaces only, like `review`: it is the owner's decision, and the MCP tool list stays at its byte budget. It is a verb
   of its own, not an `update` argument, because it writes several conversations and a transcript cut that `update` refuses on purpose
   ("never shorter").
2. **The original id stays the first part.** Each later part is a new conversation with an instant id and `started_at` of the original
   start plus its `at`, `duration_sec` from the cuts, its own title and links, inheriting only `medium`, `channel`, `tz`, `time_approximate`
   and `trust`. A part's `at` is a time into the recording, as the recorder's `[MM:SS]` / `[H:MM:SS]` lines count it.
3. **The transcript is cut, not copied.** Each transcript attachment of the original is cut at the points (the front matter and
   continuation lines stay with the line before); a later part's lines are re-timed to its own start. No full text remains.
4. **The audio stays whole on the first part.** Audio records gain `from_sec` / `to_sec`; each later part lists the same audio file
   `stored: false` with its own range. No audio is sliced.
5. **The original's file hash is kept.** A transcript record gains `sha256`, the file as first filed, so `import-calls` recognises a
   re-export of the same recording (`unchanged`, also under `retranscribed: attach`) and never recreates the merged conversation.
6. **Speakers** are copied to each part whose lines they speak. **Action items** belong to the part whose minutes hold them: every part
   is `minutes: pending`, written per part by the normal job; a conversation that already holds minutes or review decisions is refused.
7. **Atomic and repeatable.** Every part and the first update are checked (`validate_only` passes) before anything is written; later
   parts are written first and the original last, so a stopped run is finished by repeating it. The same cuts again change nothing.
   Refused: a cut at or before the start, past the end, equal or out of order, a part with no transcript line, a chat or email.
8. **The answer is recorded.** Every part carries `split_decision: split` (enum gains `split`), so the model is never asked again; the
   answered split ask is deleted in the same commit, which unblocks the minutes job for every part.

9. **The owner's answer `split` has the job cut it** (a2kay-qp1s, 2026-11-17). `write-call-minutes` is the asker, so it applies the
   answer on its next pass, as it applies `one_call`: it runs this verb through its context (`ctx.split`, in process and over the
   spoke) with the parts the ask carries (`title` and `at` of each, the first without `at`). The verb closes the ask. A refusal
   leaves the ask answered, the call blocked, and files a failure ask. The cut is never automatic: it follows the owner's answer,
   and `entity split` by hand with the owner's own parts still works and closes the ask the same way.
10. **Every part is attributed on its own.** Each part carries `attribution: pending`. The first part drops the merged
    recording's machine attribution (its `auto` links and `proposed` rows, which described every call in it) and keeps the
    owner's own decisions (`confirmed`, `rejected` rows and their links), so `attribute-calls` links each part by its own evidence.
11. **The ask proposes complete parts.** Each suggested part is named by the calendar event over it (largest overlap; a tie or no
    event falls back to the model's topic; `named_by` says which), lists the speakers heard in it and the candidate links first
    named in it. The calendar names a part and never moves its cut.

## Rejected

- *`split` as an `update` argument:* costs tool-list bytes for a verb agents must not call, and `update` refuses a shorter transcript.
- *Slicing the audio:* heavy, and the transcript's offsets already say where each call is.
- *Copying the full transcript to each part:* the owner decided the text is cut, so no whole text remains.

## History
- 2026-11-17 — amended by the owner: the answer `split` has the job cut, parts are attributed anew, the ask proposes complete parts (a2kay-qp1s).
- 2026-11-12 — accepted by the owner (a2kay-ba8o.65).
- 2026-12-03 — `record` gains an optional `locator` for a file not kept in the vault (ADR 0095).
