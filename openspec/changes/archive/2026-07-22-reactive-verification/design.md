## Context

Step 5 of the `structured-knowledge-ingestion` sequence, the last unbuilt one. Everything
it consumes already exists in the tree:

- **Statements** are a nested `statements:` frontmatter block on kinds that declare
  `supports_statements: true` (`core/schema.py:STATEMENTS_FIELD` — `content`, `link`,
  `evidence`, `attributed_to`).
- **Reification** derives a fileless statement node per statement with a deterministic
  `statement_uri(subject_uri, content)` identity, plus `has_statement` / `about` /
  `supported_by` / `attributed_to` edges (`services/graph_statement_index.py`).
- **Basis** is a `node_prop` on the statement node, computed at index time as
  `basis_from_strengths(...)` over resolved `supported_by` targets, flooring at
  `asserted` (`core/basis.py`). It is derived, never authored.
- **Evidence arrival** now has a real trigger: the drop-folder adopt sweep
  (`bootstrap/jobs/adopt_inbox.py`) produces `inbox_file` entities, and
  `project-attachment` fills a projecting entity's body from its attachment.

The gap is only the join between them. A statement floors at `asserted` and stays there,
because raising it requires a human to recall that a document they just filed proves
something they wrote earlier. Nothing prompts that recall.

Note what is deliberately *absent* and stays absent: there is no `verify_by` field (parent
D2), and no "asserted-by" evidence stub (parent Q4 — answered by the shipped code, which
simply floors at `asserted` when nothing resolves).

## Goals / Non-Goals

**Goals**

- Turn evidence arrival into a prompt: "this document may support these open statements."
- Keep `basis` un-fakeable: a proposal never moves it; only a real, human-approved
  `evidence` link does, and only via reindex.
- Reuse the triage idiom `attachment-ingestion` established, so the vault has one way to
  say "something is waiting on you", not two.

**Non-Goals**

- **Auto-attachment at any confidence.** Explicitly rejected — see D3.
- A verification-strategy library (how one proves residency, salary, title). Parent
  non-goal, still out of scope.
- Materiality/importance modelling. A separate axis from basis, as the parent said.
- Re-opening `basis` derivation or the strength ranking; both shipped and are consumed
  here as-is.
- Proposing *new statements* from a document's content. This change matches documents to
  statements that already exist. Extraction is a different feature.

## Decisions

### D1 — Proposals live in a derived table, not the vault

An evidence proposal is machinery, not knowledge: it is a guess awaiting a human, and if
it were an entity it would pollute the graph it is reasoning about. It goes in a DuckDB
table `evidence_proposal(statement_uri, evidence_uri, score, reason, status, created_at)`
alongside the graph sidecar, keyed `(statement_uri, evidence_uri)`.

Crucially it must **survive reindex**, which sweeps derived nodes and edges — so the table
is not part of that sweep. Reads join to the statement node and drop rows whose statement
no longer exists, which is also what garbage-collects proposals after a statement's
`content` is edited (its URI is content-derived, so an edit is an identity change).

`status` is `pending | dismissed`. There is no `accepted` status: acceptance is a vault
write (D5), and once the evidence link exists the statement is no longer open, so the
proposal stops matching on its own. Storing `dismissed` is what stops the job re-proposing
a match the user already rejected.

### D2 — Candidate matching: graph-local first, search as the widener

Only statements whose derived `basis` is `asserted` are candidates. A statement that
already has evidence is not "open" — best-evidence-wins means more evidence of the same or
lower tier changes nothing, and this keeps the proposal queue about closing gaps.

**Pass 1 — graph-local.** From the new evidence entity, walk: its `contained_in` parent,
the entities it wikilinks to, and the entities that link to it. Collect their statements.
Precise, deterministic, needs no text, and works before projection has run.

**Pass 2 — search-widened.** Lexically match each open statement's `content` against the
evidence entity's text, via the existing `SearchStore.lex`. This is what covers the case
the feature most needs: a contract dropped into the inbox with no links at all, which is
exactly what the adopt sweep produces.

The union is scored, ranked, and capped per evidence entity. Graph-local hits score above
search-only hits, because a structural connection is stronger evidence of relevance than
a word overlap. Each proposal carries a human-readable `reason` naming which pass matched
and why, so the queue is reviewable without re-deriving the match.

*Alternative rejected:* graph-local only. It cannot see an unlinked dropped file, which is
the motivating case. *Also rejected:* search only. With no structural prior it surfaces
plausible-looking matches on unrelated entities, and it is inert until projection has run.

### D3 — Never auto-attach, at any score

A proposal never writes `evidence` and never moves `basis`. Threshold-based
auto-attachment was considered and rejected: it would let a fuzzy text match silently
promote a statement from `asserted` to `documented`, which is precisely the failure D1 of
the parent sequence exists to prevent ("un-fakeable by assertion"). A high score is a
better prompt, not a licence.

### D4 — Triage mirrors the inbox surface exactly

The same two-nag idiom `attachment-ingestion` shipped, over one shared scan:

- an `intro` section listing pending proposals, so a session raises them conversationally;
- a `validate_vault` finding per pending proposal (`severity: info` — a pending decision,
  not a vault defect), so the queue is checkable rather than merely surfaced;
- a CLI verb to list and to dismiss.

Keep the `intro` section **small**. The L0 manifest ceiling has now been raised three
times; this change must live inside it. Report `shown`/`total` and cap hard.

**Revised during implementation.** "Small" was not achievable as a listing. A proposal
line carries two full `kay://` uris plus the statement text — ~180 chars — and the L0
budget test failed at 6979 against a 6800 ceiling with a *single* proposal present. No
amount of field-trimming closes a gap that scales at ~180 chars per row against a
default cap of five.

So the section is **tiered**, which is the idiom `discovery.py` already documents for
prose: at L0 it reports `total` only (a count is the whole nag — "2 statements have
proposed evidence; want to review?"), and at L1 (`detail=True`) it lists them, capped at
`max_entities_per_section`. The operator's full queue lives on the CLI verb, which has no
budget to keep. The alternative was a fourth ceiling bump, which would have made the L0
budget a number that moves whenever it is inconvenient rather than a constraint.

### D5 — Accepting a proposal is an ordinary `entity.update`

There is no "accept" verb that mutates the graph. On the user's say-so the agent appends
the evidence ref to the statement's `evidence` list through the normal write path; the
reindex that follows re-derives `basis` from the newly resolved `supported_by`. This is
the single most important structural choice here: `basis` keeps exactly one derivation
path, so there is no way for a proposal flow to produce a basis the files do not justify.

### D6 — An in-process serve service on the change bus, NOT a job

**Revised during implementation.** The original plan was a bootstrap job mirroring
`project-attachment`. That is not buildable: jobs run as **loopback subprocesses**
(`services/jobs/spawner.py`) whose only channel back into a2kay is the spoke `ctx`, which
exposes entity CRUD and four graph reads — no graph store, no search store, and no way to
write a sidecar table. DuckDB is single-writer and the serve process holds the handles, so
a job cannot open them either. `project-attachment` works as a job precisely because it
needs neither: it reads files off disk and writes through `ctx.update`.

Matching needs the graph store (edges, statement nodes, the proposal table) and the search
store (FTS). Both live in-process. So this ships as a third **on-serve service** beside
`make_job_trigger_service` and `make_fs_watcher_service`, subscribing to the same
`ChangeEventBus` the scheduler already subscribes to, with an interval backstop in the
same loop.

That the scheduler *also* consumes the bus in-process is the precedent: the bus is the
established in-process reactive seam, and the job runtime is the sandboxed one. This work
belongs on the former.

Consequences worth naming: the service is **not** trust-gated the way jobs are (it runs no
vault-supplied code, so vault trust is not the relevant gate), and it is **not**
spoke-gated (it needs no spoke). It runs whenever `serve` runs.

Reactive on create/update so a freshly filed document is matched while the user is still
in context; the backstop re-sweeps evidence entities with no proposals yet, covering a
missed event or a document that only became matchable once its projection filled in.
Either path filters to entities that could actually *be* evidence — carrying an attachment
or resolving an evidence strength — so ordinary note edits do no work.

## Risks / Trade-offs

- **Fuzzy matching produces noise** → capped per evidence entity, ranked graph-first, and
  `dismissed` is persistent so a rejected match never returns. If the queue is still
  noisy in practice, tighten the search cap before touching the scoring.
- **The `intro` section grows the L0 manifest again** → hard cap, small line shape, and
  the section is omitted entirely when nothing is pending. The L0/L1 split remains the
  real fix and is now overdue.
- **A statement's URI changes when its `content` is edited** → proposals for the old URI
  orphan. Accepted: reads join to the node and drop orphans, so this self-heals rather
  than needing a migration.
- **Search matching is inert before projection runs** → by design the graph pass still
  fires, and the interval backstop re-matches once the body fills. This is why the
  backstop exists rather than being purely reactive.
- **Proposal table is a new persistent store to migrate** → one table, additive, no
  backfill; it lives in the graph sidecar which already has a migration path.

## Migration Plan

Build in dependency order, `make check` green at each step:

1. The proposal store (table + migration + CRUD), with an "open statements" query on the
   graph store. Both are pure substrate, testable alone.
2. The matcher (graph pass, search pass, scoring, cap) as a service with no I/O of its
   own beyond the two stores.
3. The job wiring it to entity arrival (reactive + backstop).
4. The triage surfaces (`intro` section, `validate_vault` finding, CLI list/dismiss).

Rollback is per-step: the job can be dropped from `BOOTSTRAP_JOB_NAMES` with no schema
impact, and the table is inert if nothing writes it.

## Open Questions

None blocking. Both questions this change inherited from the parent design are closed:
**Q6** (match scope + confirm surface) is decided in D2/D4; **Q4** (how a bare assertion
is represented as evidence) was answered by the shipped code — no stub exists, `basis`
floors at `asserted`.

One thing to watch during implementation rather than decide now: whether the scoring
needs to be tunable (a constant vs. a config knob). Start with constants; a knob nobody
turns is worse than a number in a module.
