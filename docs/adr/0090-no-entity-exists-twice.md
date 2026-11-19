---
id: 0090
title: No entity exists twice; a delete can name the survivor
statement: An identical entity is never written twice; a merge collapses exact duplicates and asks about near-matches; delete takes replace_with so a duplicate's links move to the survivor.
concerns: [node-model, entity-crud]
status: accepted
decided_by: owner
updated: 2026-11-19
---

# 0090 — No entity exists twice; a delete can name the survivor

## Context

Two writers (the Mac, and the phone through Sol) alternate, never at once. On 2026-11-18 Sol held 69 commits the Mac
never saw; merging them collided on ids and left near-duplicate entities (three assessment pairs, one alias clash)
that git merged without a word. Ids are a technical problem; the business problem is the same knowledge twice.
The owner rejected per-instance id ranges and a `merge` verb: fewer tools, not more.

## Decision

1. **Identical = the same canonical content**: fields and body ignoring `id`, `created`, `updated`, path and list
   order; attachments by sha256. The parent counts: the same text under different parents is not identical.
2. **A create that matches an identical entity succeeds** and returns the existing ref, flagged `duplicate_of`. It is
   not an error.
3. **After a merge or pull**, before the push, exact duplicates collapse: the copy already on main stays, the incoming
   one goes, its links move to the kept one, the collapse is named in the commit message. "Already on main" is the copy
   the remote holds (`git cat-file` on the upstream); with neither held, the lower uri. It is `admin check_duplicates`,
   which a merge runs before the push and the owner can run by hand; a failure of the check never fails the sync.
4. **Near-matches** are entities that share a key and are not identical. The keys already exist and stay the
   only ones: the title under one parent (ADR 0052, `duplicate_entity`) and the kind's `unique` fields
   (`duplicate_value`). One behaviour everywhere, no per-kind policy: an interactive create is refused, naming the
   existing ref (returning it would silently drop the new, different content); an unattended find (after a merge, a
   job) files an ask for an agent and decides nothing.
5. **`unique` takes a compound group**: `unique: [url, [title, about]]` refuses a value in `url`, and a pair of
   `title` and `about`, only when every member of the group matches an entity of the kind. A group names two or more
   declared fields. No new key and no `on_near` setting: the rule a kind had before is the rule it keeps.
6. **`delete` takes `replace_with=<ref>`**: every link to the deleted entity (body wikilinks, link fields) names the
   survivor instead, in one commit. The survivor is another entity of the same kind that exists; a label on a body link
   becomes the survivor's title; a list holding both ends holding the survivor once. `force` is not needed. The
   survivor's own link to the deleted entity cannot move to itself, so it is dropped as a forced delete drops it.
   `items` takes it per item or beside them, so several copies go into one survivor in one call.
7. **While history sync is not ok**, every tool result carries a stop line (not a recommendation).
8. **`A2KAY_READ_ONLY=1`** hides the write tools and instructions and keeps sync to fetch and fast-forward.

Decisions 1 to 6 are built ticket by ticket under the epic a2kay-132t; this ADR is the record, each ticket is its
test. Decisions 6, 2, 5 and 3 to 4 are built first (a2kay-132t.1 to .4).

## Why

An agent resolving a duplicate with `update` and `delete` has no way to keep a link: delete refuses while links
exist, and `force` turns them into plain text, losing the connection. Fixing each referrer by hand is many calls, and
stopping half-way leaves a mixed state. One optional field on `delete` repoints every link atomically and keeps
`broken_refs` at zero, with no new tool in a list every agent pays for (the tool-list budget, ADR 0057).

## Rejected

- A `merge` verb: a new tool to carry; `delete` with a survivor is the same effect.
- Per-instance id ranges: solves the id collision, not the duplicate knowledge.
- A per-kind `on_near` policy: the owner wants one behaviour across the whole vault.
- A new `dedupe.key` beside `unique` and the title rule: a third rule for one job, and "no key means identical-only"
  would have loosened ADR 0052.
- Returning the existing entity on an interactive near-match: it silently drops what the agent sent.
- The agent fixing referrers by hand, then deleting: many calls, a mixed state when interrupted.
- Allowing a survivor of another kind: a link field accepts only some kinds, so the move could break validation.

## History

- 2026-11-19: accepted by the owner in a grill (Q1 to Q13). Same day, reading the code for a2kay-132t.3 showed the keys
  already exist; the owner chose to extend `unique` rather than add `dedupe.key`, and to keep refusing near-match
  creates (decisions 4 and 5).
