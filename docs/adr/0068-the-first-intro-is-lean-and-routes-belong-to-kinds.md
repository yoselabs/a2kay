---
id: 0068
title: Intro is a deterministic catalog and focused overview
statement: One intro exposes installed plugin/group/kind/aspect navigation, bounded overview and explicit views; read guidance and complete write contracts are separate; connection carries no personal context.
concerns: [mcp]
status: accepted
decided_by: owner
updated: 2026-11-08
---

# 0068 — Intro is a deterministic catalog and focused overview

The owner approved a2kay-t1dp and its design plan in `docs/design/a2kay-t1dp/plan.md`.
The calling host reasons; the engine discloses deterministic choices and rules. No model
classifies requests, no natural-language discovery endpoint is added, and direct find/read
remain available without an introductory ritual.

## Decision

- Keep one intro tool. Its target selectors are `view`, `plugin` or `kind`, mutually exclusive;
  `group` requires a plugin. Plugin/kind requests have `purpose: read|write`, default read.
  `cursor` continues the exact branch, purpose, revision and caller visibility.
- The default overview is a bounded plugin directory with a pending-ask notice when needed.
  It contains neither all kinds nor owner/profile prose, global rule bodies, counts or recents.
  Explicit views retain asks, stats, user, skills, constitution and copilot. There is no all view.
- Navigate installed plugins, declared groups, registered kinds and applicable aspects. The
  owner branch exposes definitions without plugin ownership; core definitions remain reachable.
  Bundled manifests supply discovery metadata. A vault may declare installed custom metadata in
  the plugin marker's `catalog` mapping, using the same description/guidance/groups/kinds shape.
  Metadata never hides a registered definition. Groups do not alter identity, storage or links.
- A read contract exposes purpose, valid query/filter choices and relationships. A write
  contract includes every applicable validation rule and plugin/global instruction even when
  accessed directly. Shared rules appear once in a batch. No mandatory rule is silently cut.
- Every directory has at most eight whole cards, also bounded by response size. Continuations
  are exact supported calls. Unknown selectors and stale/mismatched cursors have bounded,
  actionable errors. Catalog choices advertise supported operations, not stored personal data.
- Connection advertises capabilities without personal context or a mandatory first-intro call.
  Retire sections/detail/brief/omit_base throughout the replacement public surface.
- Keep the existing tool-list, overview and kind-contract budgets. Resources and tools agree.
  Correct deterministic disclosure is the acceptance gate, not a particular calling model's
  choices. No paid agent evals or real model weights are required.

## Implementation

The overview and focused views use the new selectors. Questions and skills have complete bounded
pages with scoped continuations; explicit prose/rule views return the authored content without
formatting switches. Kind contracts default to reading: declared filters, relationships and routes. Writing explicitly
requests every validation constraint, applicable plugin guidance and deduplicated global/scoped rules.
A response with `complete: false` requires its exact continuation before writing; a declaration
that cannot fit is refused explicitly rather than silently losing a rule. Shared field
definitions preserve batch budgets without dropping validation conditions. Behavior truth is the public scenarios
and unit tests; task status lives in the epic and children.

## History

- 2026-11-08 — owner approved deterministic plugin discovery and focused explicit views
  (a2kay-t1dp). Replaces the grouped-kind root, automatic owner context and the formatting
  switches. Global write rules must move into direct contracts when they leave the overview.
- Previously accepted on 2026-10-21: the root carried owner context, grouped kind names,
  a find-first line and a kernel brief; global bodies were omitted from kind contracts because
  the root already carried them. The new design removes that assumption.

- 2026-10-21: proposed (`reports/grill/l0-decision.md`, `l0-challenge.md`; a2kay-6x01.23). Built on a branch for the
  eval that decides it; not in force until the owner says yes.
- 2026-10-21: accepted by the owner; measured in filing eval 3 (usage errors 104 -> 11, calls per run roughly halved, kind agreement unchanged).
