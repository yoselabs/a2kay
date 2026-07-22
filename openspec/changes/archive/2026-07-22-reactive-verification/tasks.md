Tests-first throughout (AGENTS.md §2): each implementation task is preceded by the test
that fails without it. `make check` green at the end of every numbered group.

Step 5 of the archived `structured-knowledge-ingestion` sequence. Everything it consumes
(statements, reification, basis, the adopt sweep) already ships.

## 1. Substrate: open statements + the proposal store

- [x] 1.1 Test: `GraphStore` returns statement nodes whose derived `basis` is `asserted`,
      and excludes those with resolved evidence, given a fixture vault with one of each.
- [x] 1.2 Add the open-statements query to `services/graph_store.py` (statement nodes
      filtered by the `basis` node_prop).
- [x] 1.3 Test: the `evidence_proposal` table round-trips a proposal, is keyed on
      `(statement_uri, evidence_uri)`, and re-inserting the same pair does not duplicate.
- [x] 1.4 Test: a persisted proposal survives a full reindex (which sweeps derived nodes
      and edges), and a proposal whose statement node no longer exists is omitted on read.
- [x] 1.5 Test: dismissing a proposal persists, and the pending queue excludes it.
- [x] 1.6 Add the `evidence_proposal` table + migration + CRUD (`propose`, `pending`,
      `dismiss`), joining to the statement node on read so orphans drop (design D1).

## 2. The matcher

- [x] 2.1 Test: the graph pass proposes an open statement on the arriving entity's parent,
      on an entity it links to, and on an entity that links to it — with the arriving
      entity's body empty, proving the pass needs no text.
- [x] 2.2 Test: the search pass proposes an open statement whose `content` matches the
      arriving entity's text when there is no structural connection at all (the unlinked
      dropped-file case the feature exists for).
- [x] 2.3 Test: a graph-local match ranks above a search-only match.
- [x] 2.4 Test: proposals are capped per arriving entity.
- [x] 2.5 Test: a dismissed `(statement, evidence)` pair is not re-proposed on a later run.
- [x] 2.6 Test: matching writes no vault file — the subject's `statements` frontmatter is
      byte-identical and the statement's `basis` is still `asserted` afterwards (design D3).
- [x] 2.7 Write the matcher service: graph pass, search pass over `SearchStore.lex`,
      scoring with graph-first ranking, cap, and a human-readable `reason` per proposal.
      Constants, not config knobs (design § Open Questions).

## 3. The trigger (an on-serve service, NOT a job — design D6 revised)

A job was the original plan and is not buildable: jobs are loopback *subprocesses* whose
only channel back is the spoke `ctx` (entity CRUD + four graph reads), and DuckDB is
single-writer held by serve. Matching needs the graph and search stores in-process.

- [x] 3.1 Test: an entity carrying an attachment or an evidence strength is matched; one
      with neither is skipped without querying.
- [x] 3.2 Test: a change event for an evidence entity triggers matching in-process.
- [x] 3.3 Test: the backstop re-matches an evidence entity that matched nothing while its
      body was empty, once its projection has filled it.
- [x] 3.4 Write `services/evidence_verification_service.py` — `make_evidence_matcher_service(c)`
      subscribing to the `ChangeEventBus` plus an interval backstop, mirroring
      `make_job_trigger_service`'s shape — and register it in `serve.build_serve_server`.
- [x] 3.5 Test: the serve lifespan starts and cancels it in order with the existing two
      services (Invariant D: services stop before the stores close).

## 4. Triage surfaces

- [x] 4.1 Test: `meta.intro` lists pending proposals with their statement and proposed
      evidence, caps at `max_entities_per_section`, reports shown-versus-total, and reports
      zero when nothing is pending.
- [x] 4.2 Add the `intro` section (`_ALL_SECTIONS`, a response model, a `discovery.py`
      builder). Keep it small — the L0 ceiling has been raised three times and this change
      must fit inside it, not bump it again (design D4).
- [x] 4.3 Test: the L0 manifest still serializes under the existing ceiling with pending
      proposals present. **This failed as first built (6979 > 6800) and forced D4 to be
      revised: the section is now tiered — L0 reports the count, L1 (`detail=True`) lists
      the proposals. A line carries two full `kay://` uris plus the statement text (~180
      chars), so five of them cannot fit the ceiling by any amount of trimming. The
      operator's full queue lives on the CLI verb, which has no budget to keep.**
- [x] 4.4 Test: `graph.validate_vault` emits one `pending_evidence` finding per pending
      proposal at `info` severity and the summary counts them.
- [x] 4.5 Append the findings in `validate_vault` (the summary auto-derives from
      `row.check`, so no summary code is needed).
- [x] 4.6 Test: the CLI verb lists pending proposals and dismisses one by id.
- [x] 4.7 Add the CLI-only `admin` verbs to list and dismiss proposals.

## 5. The accept path

- [x] 5.1 Test (end-to-end): given a pending proposal, appending the evidence ref to the
      statement's `evidence` via `entity.update` and reindexing raises the statement's
      `basis` above `asserted` and drops the proposal off the pending queue — with no
      accept verb and no separate basis-mutation path (design D5).
      **Writing this exposed a gap: `pending()` joined only to `node`, so an accepted
      proposal stayed queued forever (the statement uri hashes `content`, which the accept
      does not change). Fixed where it belonged — `pending()`/`pending_count()` now also
      join the `basis` prop, so the queue is "proposals against statements that are still
      open" and drains itself. No sweep, no accept-time bookkeeping.**

## 6. Close out

- [x] 6.1 Update `docs/backlog.md`: record that the `structured-knowledge-ingestion`
      sequence is now complete, and note whether the proposal queue proved noisy enough in
      practice to want a tighter search cap. **Noise is not yet answerable — the matcher
      has never run against the real vault (the owner daemon still runs a pre-change
      build). Recorded as a thing to watch, with the two constants that would be the knobs,
      rather than guessed at.**
- [x] 6.2 `make check` green across the whole codebase, no carve-outs (AGENTS.md §1).
