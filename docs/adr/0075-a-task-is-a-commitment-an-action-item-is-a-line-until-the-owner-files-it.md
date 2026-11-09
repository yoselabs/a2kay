---
id: 0075
title: A task is a commitment; an action item is a line in the call until the owner files it
statement: A task is a kind the owner files from a call's action-item line; the lines stay text, each line's review decision is stored on the call, and every task list is a query.
concerns: [ontology]
status: accepted
decided_by: owner
updated: 2026-11-09
---

# 0075 — A task is a commitment; an action item is a line in the call until the owner files it

## Context

The owner loses action items that calls produce (633 conversations, 424 with an `Action items` section, 201
without minutes yet). The sections are written by several legacy processes and follow no enforced format: about
five in eight sampled use `- [ ] (owner) text`, the rest are plain bullets, `_(none)_` or a differently named
heading. Until now a task could only be a `list_item` under a project, with a free-text status.

The owner wants: nothing lost, a day-one review of this year's calls, tasks seen from a call, a project, a day or a
week, and no vault of thousands of files saying "this was nothing". Hermes models a task as a row with a
dispatcher; Jira as an issue with a workflow; Obsidian Tasks as a checkbox line with no identity beyond the
line; GBrain stores an open loop as an index row and has no task page type. Three designs were refused on
analysis (Opus, 2026-11-05/06): a minted id written into the minutes (a fuller version replaces the body and
wipes it), a content hash as identity with the owner's decisions hung on it (rewording orphans them), and a task
file for every detected item (about seven in ten would record "nothing").

## Decision

1. **A `task` kind** (group `work`, leaf, numeric id). Statuses `open`, `doing`, `done`, `dropped`; classes
   `live: [open, doing]` and `done: [done, dropped]`. "Blocked" and "waiting on you" are views over links and
   `waiting_on`, not states. A task may sit at the root, under a project or under a research.
2. **An action item is a line in the call's minutes until the owner files it.** The lines keep an enforced
   grammar, readable by Obsidian Tasks (`- [ ] (owner) text`, `[x]` for done, an optional `📅 YYYY-MM-DD`;
   `_(none)_` for no items). **A write whose Action items section holds a line outside the grammar is refused**,
   naming the line and the format, whether the line is new or was there before: a write never lands with an
   item nobody can read, so none is lost. The doctor reports the same rule over files that arrived without a
   write. Bodies written before the rule are normalised by the backfill (a2kay-ww3h.4), not let through.
3. **Pending items are derived** from the lines by the index. No file exists for a pending item.
4. **A decision is stored per line.** The conversation carries `actions_reviewed`, a map from the hash of the
   normalised line to `confirmed | waiting | done | not_mine | dismissed`. A changed line is a new line; an unchanged
   line keeps its decision. `sources` keeps its existing conversation-link set; one immutable `source_action`
   holds `{conversation, line_key, quote}`. Confirming creates one task for that pair, independent of its later
   title, status or parent. MCP uses `update(ref, version, review={line_key, decision})`, exclusive with ordinary
   changes and `force`; CLI and internal API also expose `entity review`. A stale version is refused; reread and
   retry returns the existing task. A partial write is recovered from the task's source file, including when
   indexing or recording the decision failed. Reviewed rows remain indexed with `status: reviewed`, outside
   `@live`, so source disappearance can be derived without discarding provenance.
5. **Every list of tasks is a query** (pending, waiting on others, to review, today, per project, per call). A
   view has no storage of its own.
6. **Trust.** A task with a low-trust source is `trust: low`, its quote is data, and only the owner raises it.
   A transcript cannot confirm an item. Jobs cannot invoke review or forge its fields. In chat, the interactive
   agent relays the owner's explicit decision; MCP does not independently authenticate the owner's utterance.
   A new task also retains its source's sensitivity.
7. **Urgency** is `today | soon | week | later`, default `soon` (within two days), set by a person or an agent
   asked to; inference waits.
8. **A tick on a line whose task is still open is a done-signal suggestion** the owner confirms, never a status change.
9. **Recurring ingestion is deterministic and separate from minutes generation.** A one-minute folder scan
   reuses recording identities and attachment hashes, catching missed scans without a separate cursor.
   `max_imports` bounds new conversations; `limit` still bounds explicitly requested revised attachments.
   Changed transcripts are reported by default. Attaching a revision retains earlier attachments, authored
   minutes, review decisions and tasks; repeated revisions of one format get distinct content-based names.
   Scan results distinguish waiting files, recorder failures and vault failures. Minutes generation remains
   subject to its separately approved model budget; ingestion neither invokes a model nor confirms tasks.
10. **Pending call minutes use the same recurring worker.** `write-call-minutes` reacts to conversation creation
    and scans every minute for missed events. It reads verified attached transcript bytes and requests the four
    minutes sections, including explicit action candidates or `_(none)_`. The source remains attached and low
    trust. Existing notes are retained; authored minutes or review decisions require the owner instead of
    regeneration. A versioned write clears `minutes: pending` only after validation succeeds. Revised sources
    never automatically requeue completed minutes. Failed output and budget refusal retain pending work and
    create a durable failure ask. Coverage counts the scan's pending calls and names only its uninterrupted
    successful prefix; it never claims later successes filled an earlier gap. Excessive source input is refused,
    never silently truncated. Unverified knowledge-base links are refused. Model attempts obey ADR 0078;
    generated candidates cannot confirm commitments.

## Consequences

- The first ticket is the kind and its views for hand-made tasks; the grammar, the derived rows, the review verbs,
  the backfill migration (an isolated package) and a minutes-writing job (needs the spend cap, a2kay-g0wf.1) follow.
- A body replacement cannot lose a decision, and a task whose source line disappeared is shown as such.
- Reversal: lines to a typed field, or a field to lines, is mechanical. Renaming `task` or its link fields rewrites
  every task file, so those names are settled here.
- Nudging, incubation, a board screen, recurrence and `owner` as a link to a person are out of this decision.
- Supersedes the open question of a2kay-6x01.12 and gives a2kay-6x01.70 its answer.

## History

- 2026-11-09: implement the owner's recurring-pipeline steering from the epic, separating deterministic
  import scans from model work. Live jobs remain untrusted; this design does not authorize processing.

- 2026-11-09: owner accepted an opinionated, reversible review flow after Astra consultation. Preserve the
  shipped `sources` contract and add structured origin instead of replacing it. Keep the eight-tool MCP surface
  by using an exclusive review operation on `update`; retain original evidence and recover interrupted writes.

- 2026-11-06: decided by the owner after an adversarial review of four designs (a2kay-ww3h). Step 1, the kind, shipped first.
- 2026-11-06: the owner chose to refuse every bad line on write, old bodies included, over letting legacy lines through or listing them as work to do later ("writes should never succeed if there is a problem with the format"). The backfill is therefore urgent: until it runs, an update to a call with a plain-bullet section is refused with the fix.
