---
id: 0102
title: A job asks only what only the owner knows
statement: A bundled job creates an ask only when the answer changes a consequential decision and only the owner can supply it; ordinary review stays on the inbox item, proposed attribution or proposed task.
concerns: [jobs, ontology, owner-ui]
status: accepted
decided_by: agent
updated: 2026-12-30
---

# 0102 — A job asks only what only the owner knows

## Decision

A job asks the owner only when the answer matters and only the owner knows it. Review already represented by an entity or a
proposed row waits there. An ask must earn the interruption.

1. **Evidence matching starts with open assessments and their direct links.** A document and assessment must name each other
   through a deliberate link in either direction, such as a body wikilink or `related`. Shared containers, links to the subject,
   search hits, `derived_from`, `about`, `contained_in`, `evidence`, `counter_evidence` and `rejected_evidence` do not qualify.
   Document eligibility, backing evidence, remembered answers, existing asks and queue caps still apply. The ask explains the
   direct link and asks whether the document supports, contradicts or is unrelated to the claim.
2. **The inbox item is the review queue.** `adopt-inbox` creates no asks. `inbox` declares
   `ui.queue: {status: status, waiting: open}`, with its existing `arrived_at` time and `new`/`parked` open statuses, so it appears
   on Triage. The owner absorbs, parks, triages or drops the item directly.
3. **Weak attribution stays proposed.** `attribute-calls` keeps the proposed row in `attributions`; no ask, answer handler or
   ask-cap deferral. Strong matches still link automatically. Job-failure asks remain.
4. **An uncertain commitment match becomes its own proposed task.** If the judge is unsure or names an unknown task,
   `read-the-call` files the saying with links to every similar candidate in its body. A duplicate costs less than a wrong
   merge; the owner reviews every proposed task. The source and excerpt prevent a repeated run from filing the saying again.
   If a task already has that title, the new title includes the source call and timestamp to distinguish it.
   A confident match still merges. Job-failure asks remain.
5. **Old asks are retired only by an explicit command.** `a2kay migrate --retire-asks` reports changes on a temporary copy;
   `--apply` changes the vault. Plain migration and server startup never invoke it. The isolated migration package applies
   answered asks using their former semantics before deleting them; an answer that cannot be fully applied stays intact.
   Unanswered inbox and attribution asks are deleted without inventing answers. Evidence asks stay only while their pair
   meets the new rule. Unanswered match asks file their candidate as a proposed task naming the similar task, preserving
   source sensitivity; an unfileable candidate stays in its ask. Other askers are untouched. Reports count retired and kept
   asks per asker, and repeated application changes nothing further.

## Deployment before retirement

The jobs continue applying answered asks from the previous release until the owner retires them. Unanswered old commitment
match asks hold their calls and sayings out of filing. An inbox kind without a loaded `ui.queue` still gets the old adoption
ask; retirement keeps it and requests `a2kay migrate` first. Remove this transitional answer handling after old asks are retired.

## Why

The owner's vault accumulated 178 open asks, nearly all incidental questions. They repeated decisions already waiting on
inbox items, proposed attributions and proposed tasks, or inferred an evidence relationship from mere proximity. The queue
obscured the questions that needed the owner's knowledge.

## Rejected

- **Ask whenever confidence is low:** uncertainty alone does not justify an interruption.
- **Merge a doubtful commitment:** a wrong merge destroys the distinction; a proposed duplicate preserves both sayings.
- **Retire asks automatically:** an owner's answer or an unfiled candidate must survive until it is safely applied.

## History

- 2026-12-30: the owner requested asks only when the answer matters and only the owner knows it. The agent chose these specific implementation rules; they await owner review.
