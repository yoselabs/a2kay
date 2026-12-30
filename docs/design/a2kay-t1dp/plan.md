# Intro: deterministic discovery and focused overview

Bead: `a2kay-t1dp`  
Decision approved by the owner: 2026-11-08  
Implementation owner: Pixie development session

This is the requested design and implementation plan. The epic bead holds the
acceptance criteria; scenarios and unit tests become the behavior contract.
Implementation status and dependencies belong in Beads, not this document.

## Problem

The present `intro()` mixes an owner profile, all kind names, global rules,
navigation, skills and pending questions. Grouping every kind does not bound the
response when the ontology grows. `detail=True` expands unrelated sections
together. A kind response mixes query guidance with its writing contract.

The documented plugin hierarchy is not implemented: `CONTEXT.md` describes
`intro(plugin=...)`, while accepted ADR 0068 describes the current grouped-kind
root. The redesign must reconcile those sources explicitly.

The owner wants the calling model to reason about a deterministic catalog. The
knowledge engine must not classify user requests with another model or require
a natural-language question endpoint for discovery. Whether a particular host
model chooses well is outside the implementation acceptance criteria.

## Decision

Keep the existing `intro` tool and its broad responsibility. It provides three
request families: a compact overview, hierarchical capability discovery, and
explicit focused views. Do not add another discovery tool or rename `intro`.

Connection instructions advertise the knowledge base briefly and truthfully.
They contain no owner identity, profile prose, preferences, current projects,
questions or other personal content. They do not say to call `intro` first in
every conversation. The host may use `find` and `read` directly.

Discovery follows installed plugins, optional declared groups, then kinds and
aspects. Entity relationships remain independent of this navigation hierarchy:
search and links can cross plugin boundaries.

## Request contract

The target arguments are:

```python
intro(
    *,
    view=None,
    plugin=None,
    group=None,
    kinds=None,
    purpose=None,
    cursor=None,
)
```

`kinds` accepts a nonempty array of canonical names, including a singleton. Explicit
contracts always return a `kinds` array in request order. Singular `kind` is retired
without an alias or scalar coercion. The three
selectors `view`, `plugin` and `kinds` are mutually exclusive. No selector means
`view="overview"`. `group` requires `plugin`; `purpose` selects reading, writing or both
for plugin/kinds requests and defaults to reading when omitted there. A supplied
purpose on a focused view is
refused rather than ignored. A cursor continues exactly one request scope.

Retire `sections`, `detail`, `brief` and `omit_base` throughout the public surface,
tests and documentation. Do not add aliases or compatibility readers. Omission,
shared-rule deduplication and progressive disclosure belong to the response
contract, not a combination of formatting switches.

| Request | Response |
| --- | --- |
| `intro()` | Bounded plugin directory, short pending-ask notice when applicable, navigation and catalog revision |
| `intro(plugin="healthcare", purpose="write")` | Plugin operating guidance and bounded groups or kind/aspect choices |
| `intro(plugin="healthcare", group="laboratory", purpose="write")` | The selected declared branch and its next calls |
| `intro(kinds=["lab_result"])` | Kind purpose, query routes, relevant filters and relationships |
| `intro(kinds=["lab_result"], purpose="write")` | Complete applicable write contract and evidence requirements |
| `intro(kinds=["project", "decision"], purpose="both")` | Exact selected query/write union, with common definitions and rules once |
| `intro(view="asks")` | A bounded list of pending questions and their existing supported actions |
| `intro(view="stats")` | Existing explicit graph/knowledge-base statistics |
| `intro(view="user")` | Owner context on explicit request |
| `intro(view="skills")` | A bounded skill directory |
| `intro(view="constitution")` | Explicit global rule disclosure |
| `intro(view="copilot")` | The owner's authored prompt, when present |

Healthcare names in this plan are fictional fixture definitions. This change
does not install healthcare or BDLC, invent their domain models, or namespace
all existing kinds differently. Discovery uses the canonical names already
registered by the ontology.

The overview is requested content, not automatic connection context. It never
includes all kind names, profile text, recents, per-kind counts or global rule
bodies. Pending asks remain discoverable without listing their contents at root.

There is no `all` or `everything` view. There is no new change-feed view in this
scope. Existing asks and statistics do not establish a complete activity feed or
changes since a previous session. New diagnostics or modification proposals
need their own specified source; displaying one never authorizes its execution.

## Catalog and guidance

Build the catalog from the registered ontology and installed plugin metadata.
Reuse the existing ontology/manifest substrate before introducing any new
abstraction. Resolve the shelf loop only if new generic substrate is actually
needed.

Each plugin exposes a concise purpose and declared groups. Each kind/aspect
card exposes its canonical identifier, purpose, applicability, nearest relevant
alternatives when declared, and an exact supported next call. Do not infer new
domain rules from arbitrary entity bodies. Plugin descriptions should explain
what the capability is for; opaque acronyms and packaging descriptions are
insufficient authored guidance.

Every registered kind must remain reachable. Kinds without an owning installed
manifest appear in an explicit owner-defined branch. They must not disappear
because a loader currently reads only bundled manifests. Groups organize
discovery; they do not change entity identity, ownership or storage placement.

A read contract contains actual supported query predicates/operators, routes,
filter values/classes and relationships. The query compiler defines query support;
writable fields are not a substitute. It does not teach inherited writing fields or storage layout.
A write contract contains all required fields, conditions, anchors, body rules,
identity/parent requirements, applicable aspects, attachment rules and scoped
guidance. It includes applicable plugin/global guidance when accessed directly.
It cannot depend on the caller having read the overview first. Both is the exact
semantic union of the selected read/write contracts, without expanding unrelated
kinds, focused views or personal content. Write guidance includes identity/basic
lookup without presenting it as an arbitrary query contract.

Share common rules once in multi-kind responses. Preserve each kind's specific
rules. A schema projection must be derived from the same definitions as actual
validation; do not maintain a second hand-written set of constraints.

## Writing behavior

Knowing a generic document schema is not proof that it is the appropriate
destination. Intro's short writing guidance tells the host to discover suitable
specialized destinations before filing unfamiliar material. Repeated equivalent
work can reuse the chosen destination while the catalog/contract is current.

For a laboratory-report fixture, the deterministic route is:

1. The host inspects enough of the material to identify what it is.
2. Healthcare's writing directory exposes laboratory results and explains when
   that kind applies, compared with a generic document.
3. The host requests that kind's complete write contract.
4. The host resolves actual entity references and checks for an existing record.
5. It creates or updates the domain entity and attaches the report as evidence.

An aspect may enrich an existing person/project rather than create a duplicate
role entity. Competing plausible destinations expose their declared distinctions;
the host resolves the choice or asks the owner. Generic filing is a deliberate
fallback after checking appropriate branches. A partial page does not prove that
no specialized kind exists.

The engine does not silently reroute a write, classify arbitrary files, or block
generic writes merely because no discovery receipt was presented. Those would
be additional product policies, not consequences of this catalog design.

## Bounds, cursors and presentation

Every directory, group, operational list and error candidate list is bounded.
Use an initial maximum of eight directory entries per page, subject to the
existing byte/character ceilings. Stop between whole cards and give an explicit
continuation call. One plugin with hundreds of kinds must be as navigable as
many small plugins. Never emit an unbounded registered-kind list in an error.

Keep the existing 12,288-byte tool-list ceiling, 2,050-character overview fixture
ceiling and 5,120-byte per-kind contract target. Retain applicable multi-kind
budget tests. Do not silently raise a ceiling. If a complete write contract cannot
fit, improve its declaration/projection or explicitly expose incompleteness and
continuation; never silently cut a mandatory rule and call the result complete.

Catalog revision is derived deterministically from the relevant registered
definitions and discovery metadata. Cursors bind to revision, selected view or
branch, purpose and caller visibility. Changed definitions or mismatched scope
produce a focused refusal with a valid restart call. A stale cursor cannot skip
newly installed specialized kinds by continuing a retired snapshot unnoticed.

Return concise readable cards and usable next calls from typed results. Maintain
machine-readable meaning without independently authored text/JSON contracts.
Preserve the no-output-schema tool-list decision. Inspect actual MCP text and
structured fields instead of assuming that every client duplicates their token
cost. Resource rendering must not silently omit information while claiming to
mirror the corresponding tool view.

Distinguish an unknown selector, an exhausted branch, a truncated page, no visible
entities from `find`, and an unavailable index. A catalog advertises supported
operations, not proof that matching personal data is stored. Privacy behavior
must agree with the configured sensitivity mode.

## Implementation sequence

The child beads are the execution tracker. Implement one independently reviewable
slice at a time, with the relevant failing public scenario before its code.

1. `a2kay-t1dp.1`: formalize the approved decision in ADR 0068 and `CONTEXT.md`; regenerate the
   ADR index. Add the catalog request/response models and registered metadata
   projection, then prove bounded plugin/group discovery and custom-kind reachability.
2. `a2kay-t1dp.2`: replace the connect pitch and overview behavior. Expose focused asks/stats/
   user/skills/rule/prompt views with pagination and precise selector errors.
   Retire the old switches everywhere; update MCP contract snapshots deliberately.
3. `a2kay-t1dp.3`: split read guidance and complete write contracts. Deliver direct-access plugin
   rules, specialization/aspect guidance and deduplicated multi-kind contracts.
4. `a2kay-t1dp.4`: complete catalog revisions/cursor handling, resource parity and broad
   cross-surface regression coverage; clear the entire quality gate.
5. `a2kay-t1dp.5`: the owner-approved API refinement uses list-only `kinds` and stable array
   results, adds exact scoped `both`, derives query disclosure from the compiler and bounds
   every mode. Update all callers and generated navigation; preserve .1-.4 as completed work.

Slices may be adjusted to keep a green public surface at each landing. Changes
to shared source files are serialized in the Pixie session. Before changing a
function, inspect its lineage row; after source changes, run `just change-report`
and justify or remove flagged growth. Read the local primitive shelf before
adding private helpers; follow the shared shelf loop for generic substrate.

## Acceptance and verification

Extend `tests/usecases/surface/get_oriented_in_an_unseen_vault.feature` and the
existing relevant goals. Use phrases from `tests/usecases/STEPS.md`; test a
single-call parser rule in an existing unit table instead of another scenario.

The deterministic acceptance cases are:

- Connection instructions contain capability guidance but no owner identity,
  profile prose, preference values or unconditional first-intro instruction.
- Overview exposes plugins and a pending-ask notice, not all kinds or questions.
- Large single-plugin and many-plugin fixtures are bounded; continuation visits
  every permitted entry without omissions or duplicates on a stable revision.
- Owner-defined kinds and aspect choices remain reachable.
- Plugin/group selectors reveal actual registered kinds and validated next calls.
- A healthcare fixture exposes the lab-result destination, its distinguishing
  guidance, complete write contract and attachment requirements. The scenario
  follows these calls to create that entity with fictional evidence attached.
- An aspect workflow enriches one existing entity rather than duplicating it.
- Read contracts expose valid filters/relations without unnecessary write schema.
- Direct and batched write contracts include every applicable required rule;
  shared rules are emitted once and current validation agrees with the projection.
- Pending questions and each retained focused view remain explicitly accessible.
- Mixed selectors, unsupported views and stale/mismatched cursors give focused,
  bounded errors and valid recovery calls.
- Direct `find`/`read` still work without an introductory ritual, including links
  across plugins. Visibility agrees across views and sensitivity modes.
- Tool results/resources agree on the represented view, and all size budgets hold.

Do not gate this implementation on the behavior of a modest or particular host
model. Model choice and reasoning quality are the caller's responsibility. No
paid agent evaluation, real model weights or probabilistic host-selection test
is required. The contract must deterministically expose the correct choices,
guidance and supported actions; it cannot guarantee that a caller chooses them.

Use throwaway fictional vaults only. No live vault edits, job activation, model
calls or deployments are part of this epic. Keep tests within 10 s CPU each, including subprocess CPU in the call phase
and use fakes at expensive boundaries. Done requires `uv run just check` green
over the entire codebase, plus the bead's scenarios and change-report review.
No code commit, merge or push is authorized by this plan alone.

## Related work and exclusions

Coordinate `a2kay-ba8o.19`, `.20`, `a2kay-8xm6`, `a2kay-3ujo` and `a2kay-4ayk`
against this contract to avoid duplicate implementation. Do not close their
unmet criteria merely because this plan references them.

Excluded: owner/person storage refactor; new healthcare or BDLC packages;
retrieval ranking changes; automatic resource attachment; a new activity feed;
spend-cap implementation; retired model jobs; live migrations; deployments; and
tracker reconciliation. The existing Pixie session owns development; the Mac
session prepares this plan and coordinates through Beads.
