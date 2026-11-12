---
id: 0083
title: A stage is a kind under a project, numbered by a per-project handle
statement: stage is a kernel kind under a project, ordered by its per-project handle; a page names it with one link[stage]; project.stages is gone.
concerns: [ontology]
status: accepted
decided_by: owner
updated: 2026-11-12
---

# 0083 — A stage is a kind under a project, numbered by a per-project handle

## Context

A project that runs in phases (a hiring pipeline, a rollout) kept its phases as `project.stages`, a list of names, and
pages said `stage: <name>` in free text. Nothing dated a phase, said what ends it, ordered it reliably (one list was stored
alphabetically) or told the current one; an agent tracked a pipeline in a README table instead (a2kay-rj2w). The owner
decided on 2026-11-03 that stages are wanted even if underused, and that a kind is fine. ADR 0050 settled the open
identity question: ids are global per kind and a number under a parent is a declared handle, not a qualified ref.

## Decision

1. **`stage` is a kernel kind**, a leaf under a `project`: `title`, `status` (`planned`, `active`, `done`, `skipped`;
   planned and active are live), `starts_on`, `ends_on`, `goal`, `exit_criteria`; the body may hold an Outcome section.
   Its id is a number and its file is `Projects/{slug}/stages/{id:04}-{slug}.md`.
2. **Its order is its handle** (`Stage {n}`, scope parent), minted per project as `decision` does (ADR 0050 item 3). There is
   no `seq` field. **The current stage is derived**: the one whose status is `active` (`find` the project's stages with
   `where {status: active}`); nothing is stored on the project.
3. **A page names its stage with one `link[stage]`**: `doc`, `observation`, `assessment`, `decision`, `question`, `option`,
   `experiment`, `journal`, `list` and the new `conversation.stage`. It was a string on all but the conversation.
4. **The stage must be of the page's project.** `stage_not_of_project` (block at write, a doctor finding): the stage's
   parent is neither the page's parent nor a project in its `projects`. `outside_stage_range` (info, advice for the
   doctor): the page's date is outside the stage's `starts_on`..`ends_on`.
5. **`project.stages` is dropped.** Vault format 11: `a2kay migrate` makes a stage entity from each name of the list, in the
   list's order, links the pages under the project (or naming it in `projects`) whose `stage` is that name, and drops the list.
   What it cannot decide it asks (ADR 0084): a name no stage has, an alphabetical list's order, a stage's dates; it
   backfills nothing by date, and the doctor names pages outside the dates the owner gives.

## Consequences

- The kind costs the intro one more entry; its write contract stays inside the per-kind budget and the tool list inside its cap
  (the kinds ride in the intro, not in the tool schemas).
- A pipeline is a project with a stage per step; the current step is a `find`.
- `research.stages` is untouched: only a project has stages.

## Rejected

- *A qualified ref (`project/harbor/stage/2`):* ADR 0050.
- *`seq` beside the handle:* two orders for one list; the handle is the order.
- *`project.current_stage`:* a second source of truth; the active stage says it.

## History
- 2026-11-12 — accepted with the build (a2kay-ba8o.38, a2kay-rj2w), the owner having chosen ADR 0050's identity on 2026-11-11.
- 2026-11-12 — item 5 folded with ADR 0084: unmatched names, lost order and missing dates become questions, not leftovers.
