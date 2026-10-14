---
id: 0048
title: Matt Pocock's flow replaces OpenSpec; beads stays the tracker
statement: Grill against CONTEXT.md and the ADRs, spec in the epic bead, tickets as child beads, tests-first one ticket per commit; behaviour truth is the tests, with no separate spec documents.
concerns: [process]
status: accepted
decided_by: owner
updated: 2026-10-14
---

# 0048 — Matt Pocock's flow replaces OpenSpec; beads stays the tracker

## Context

a2kay kept two homes for what the system should do: `openspec/specs/` (59 capability documents,
a change proposal per edit) and the tests (Gherkin use cases from ADR 0047, plus unit tests). They
drifted. After the October ontology epic the spec documents still described `children:` and packs
that the code and the features no longer had. Nobody read a spec to learn behaviour, because the
scenario that runs is the one that cannot lie. The OpenSpec flow (proposal, design, specs, tasks,
apply, archive) also cost a change directory and three documents for work that a bead already
tracks.

## Decision

1. **OpenSpec is removed**: the `openspec/` tree, its skills and its slash commands, and the gate
   and hook steps that touched it. Git history keeps the old material.
2. **The flow is**: `grill-with-docs` (sharpen the idea against `CONTEXT.md` and the ADRs,
   updating them) then `to-spec` (the spec is written into the epic bead's description, label
   `ready-for-agent`) then `to-tickets` (child beads under the epic) then implement tests-first,
   one ticket per commit.
3. **Beads (`bd`) stays the issue tracker.** The spec of a change lives in its epic bead.
4. **Where truth lives**: vocabulary in `CONTEXT.md`, decisions in `docs/adr/`, behaviour in the
   use-case `.feature` files and the unit tests. There are no separate spec documents.
5. **`@spec:<capability>` tags stay** on the features, unchanged. They are capability labels; the
   list of them, grouped by domain folder, is the table in `tests/usecases/README.md`.

## Consequences

- One home for behaviour, and it is executable. A behaviour change is a changed scenario.
- Specs are as long-lived as their epic bead; once the epic closes, the tests carry the behaviour.
- Older ADRs, research and design docs still name OpenSpec changes. They are history and are not
  rewritten; their `openspec/` links no longer resolve (`git log` finds them).
- AGENTS.md §2 "Changes go through OpenSpec" is replaced by the flow above.

## History

- 2026-10-14: decided (owner).
