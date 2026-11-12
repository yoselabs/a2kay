---
id: 0085
title: The research names the projects it serves
statement: project and research stay two kinds with no nesting; the dependent side names what it serves, so research.projects links the projects and project.research is gone.
concerns: [ontology]
status: accepted
decided_by: owner
updated: 2026-11-12
---

# 0085 — The research names the projects it serves

## Context

A design review on 2026-11-12 asked whether a research should nest under a project. The two differ in how they end: a
project ends with something we have (a delivery, a build), a research ends with something we know (a finding). A research
often serves one project, sometimes several, sometimes none, so it cannot live under one. `project.research` listed the
researches a project used, and nothing in the engine read it; the live vault holds a single entry. ADR 0083 removed
`project.stages` for the same reason: a parent-side list of what depends on it is a second copy that drifts.

## Decision

1. **`research.projects` is `set[link[project]]`** (M:N, child side). A project's researches are
   `find(backlinks_of=<project>, edge=projects)`. The research stays a root kind; no `parents` change.
2. **`project.research` is dropped.** Vault format 12: `a2kay migrate` copies each entry onto the target research's
   `projects` (adding, never duplicating) and drops the field from the project. An entry whose research does not exist is a
   question (ADR 0084, `research-missing:<project>:<research>`): `drop` it, or `create` a research of that id. It is never
   skipped silently, and the project keeps the entry until answered.
3. **Amends ADR 0043 item 6**: the `part_of` posture becomes "the dependent names what it serves". `part_of`,
   `conversation.projects`, a page's `stage` and now `research.projects` all sit on the dependent side.
4. **The kind test** goes into both `when_to_use`: when it ends, do I have something (project) or know something (research)?
5. **The refusal helps**: a research created under a project is refused `child_type_not_permitted`, and the hint names the
   field to set (`projects` on the research), since the research now has a field linking the project.

## Consequences

- The vault format is 12 (ADR 0051): a vault at 11 or older is refused until `a2kay migrate`.
- The kind files and CONTEXT.md carry the test; the intro per-kind budget (5,400 B) and the MCP tool-list cap (12,288 B) hold.

## Rejected

- *A research under a project:* a research serving two projects, or none, has no single parent.
- *Keeping `project.research` beside `research.projects`:* two sources of truth for one edge.

## History
- 2026-11-12 — accepted by the owner after a read-only design review (a2kay-ba8o.66).
