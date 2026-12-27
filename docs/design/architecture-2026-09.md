# Architecture exploration — 2026-09-20

Four independent designs for a2kay's core, an adversarial review of their synthesis, seven
measured claims, and the checks against this repo's own tracker and ADRs.

**This document is the record of why Stage 3 is deferred.** The plan it produced lives in the
Stage 1 / Stage 2 issues in `bd`. Read this when someone proposes one of the deferred ideas
again, or when a deferral's trigger is reached.

Method: the `codebase-design` vocabulary (module, interface, depth, seam, leverage, locality)
and its deletion test. Domain terms follow `CONTEXT.md`.

---

## The question

Alex asked for an architecture, not a fix list, under two constraints that shape every answer:

- **No human will write this code.** A fleet of agents will. An extension point must be a
  declared slot; filling it wrong must be a type error or a failing test; forgetting to fill it
  must not be a silent skip.
- Patterns are wanted, including unusual ones, from any language or industry, if they buy
  structure.

Two decisions were taken up front: rebuild the derivation core (the verb wire contract and the
vault layout stay), and a supervised one-time vault migration is permitted.

## The constraints that killed the obvious answers

| constraint | evidence | what it rules out |
|---|---|---|
| Reads must be total | `core/schema/coerce.py:9-11` — one job file with `timeout_seconds: "5m"` made every job in its directory undiscoverable | a raising parser at the read edge |
| The DuckDB index-churn FATAL is uncatchable and poisons the connection | three recorded sightings: `graph_indexer.py:281-288`, `graph_store_schema.py:163-170`, `:198-206` | delete-then-reinsert per write; secondary indexes on churned columns |
| Cold start must fit the MCP 30 s handshake | `app.py:149-157` — full re-derivation broke it past ~250 entities | "just rebuild the sidecar" as an invalidation strategy |
| Entity types are user data, known at runtime | `ontology.register` writes a `.yml` and the live server must serve it | exhaustive `match` / closed unions over entity types |
| Every line is written by agents, none reviewed line by line | the premise | invariants held by convention or by a docstring |
| The verb wire contract is frozen | `tests/mcp/test_mcp_surface_invariant.py` pins exactly thirteen tools | anything needing a new wire shape |

The fourth is the sharp one: it is why "generate strict types from the kinds" and "check
exhaustively at compile time" pull in opposite directions, and every design had to pick a side.

---

## The four designs

Each was produced independently, with a mandate to commit fully to one framing and to say so
where the framing did not fit rather than bending it.

### A — the vault is a source language, the sidecars are object files

Nanopass-style typed passes (Sarkar/Waddell/Dybvig, ICFP 2004), LLVM's `AnalysisUsage` for
declared reads/writes, *Build Systems à la Carte* (Mokhov et al., ICFP 2018) for the
scheduler × rebuilder choice, content-addressed fingerprints, and z-set deltas (DBSP) instead of
delete-then-reinsert.

**Best idea, and the one that survived: a pass takes no store.** Today `_index_edges_for` calls
`store.resolve()` (`graph_indexer.py:433`) and `find_node_under_path` (`:541`) mid-derivation, so
a unit's output depends on other units' *current derived state*. That is why incrementality here
cannot be sound. Removing the argument makes the wrong thing unwritable rather than discouraged.

**Its own admitted cost, which is why the trace store was dropped:** a stale-but-plausible trace
silently skips work — a failure mode strictly worse than today's, which is slow rather than
wrong.

### B — facts all the way down

Observes that `node_prop (node_uri, key, value)` is already a component table and
`graph_store.py:397` already joins it generically — a2kay half-built an entity-component-system
and named it nothing. Python produces base facts only; everything derived is a rule over them,
in declared strata, with Datalog's order-independence as the discipline (Soufflé; Doop,
Bravenboer & Smaragdakis OOPSLA 2009).

**Best idea: pending references stop existing as rows.** `d_pending_ref` is
`d_ref ANTI JOIN d_resolved` — a reference binds the instant its target's facts exist, because
the join then succeeds. That deletes `promote_pending`, `_promote_inbound_pending` and both
per-write full scans, not by optimising them but by removing the concept they served.

**Second: derived tables carry no UNIQUE constraints and are only ever written by
`CREATE OR REPLACE TABLE … AS SELECT`** — which is precisely the escape hatch the v11→v12
migration was already forced into (`graph_store_schema.py:198-206`). A principled answer to the
uncatchable FATAL.

**Admitted cost:** debugging a missing derived fact means a join in a four-deep chain returned
nothing and SQL tells you nothing about which. The design requires `admin explain` in wave 0 or
it is worse than what it replaces.

### C — a typed domain behind ports

Parse-don't-validate (King, 2019), value objects (Evans), functional core / imperative shell
(Bernhardt, 2012), ports with two adapters each.

**Best structural insight: two strata.** Identity, location and lifecycle are a *closed* set
governed by a2kay's code; content fields are an *open* set governed by the user's ontology. Rich
types pay their full price on the closed stratum and buy nothing on the open one. `Entity`
carries its own `EntityType` — the nearest honest approximation of a dependent type in Python.

**Best concrete contributions:** a `WritePlan` applied all-or-nothing in two phases, killing the
three-writes-per-create and unifying `if_version`; and `MoveDir` emitted only when
`effective_shape() == "container"`, which is the fix for the leaf-move bug.

**The constraint it found that the others missed:** `frontmatter_io.read` returns ruamel's
`CommentedMap` on purpose, so a pure core that rebuilds frontmatter from typed values destroys
every comment the user wrote. Ops must carry a key-level patch, not a document.

**Admitted cost:** six waves touching essentially every module; no autocompletion for
user-declared types; `World` erodes toward "the domain fetches things" unless capped.

### D — one declaration, many surfaces

Smithy's shape (protocol-agnostic model, traits as the extension mechanism), applied to a2kay's
two hand-authored artefacts: the ontology and the verb model.

**Best ideas:** a verb's response shape *derived from its return annotation*, so the twelve
restated `@verb.list_` column tuples and the ten `list[dict[str, Any]]` returns cannot exist; and
**one generated job `ctx` class with two backends**, so the in-process and over-the-wire surfaces
cannot diverge — the bug class AGENTS.md §2 records having already bitten once.

**The crisp technical resolution to the totality problem:** validate field-by-field through
per-field `TypeAdapter`s and assemble with `model_construct`, which cannot raise. One malformed
value is one finding, not an aborted walk.

**Admitted cost:** the generated ctx is no longer a file you can jump to; `router.tools` remains
the one restatement the design cannot remove.

---

## The synthesis, and the attack on it

The four compose better than they appear to, because each is strongest on a different layer:
D's compiled types as the keystone, C on the write path, A on extraction, B on derivation.

An adversarial review was then run against that synthesis. It landed, hard, in four places.

1. **A self-contradiction.** The synthesis rejected A's trace store as "silently wrong," then
   adopted a `(size, mtime_ns)` gate one layer down — which *is* a fingerprint store, and a less
   sound one: a same-length edit or a `git checkout` defeats it. **Dropped.**
2. **The ontology is not in DuckDB.** `relation_names()`, `supports_statements`,
   `default_strength` and `effective_shape()` live in `OntologyStore`, live-editable at runtime.
   Pure-SQL strata would need a fifth derived store with its own staleness problem — introduced
   by the layer whose selling point is that staleness is impossible. **B narrowed to the
   ontology-independent relational core.**
3. **`node_prop` is both a write-path table and the home of derived values** (`strength` via
   `set_prop`, `basis`). It cannot be a view and a DELETE+INSERT target at once, and
   `graph.query(where=…)` is on the frozen surface.
4. **Widening accepted reference spellings increases ambiguity.** `resolve()` binds only on
   exactly one match (`graph_store.py:600-608`), so padded ids that bind cleanly today would
   become ambiguous → pending → a wave of new `broken_ref` findings on the live vault.

It also argued a cheaper design gets past 80% of the value with nine independent changes. On the
evidence, it was right, and the final plan is that shape.

---

## What was measured

Against pydantic 2.13.4, ruamel 0.19.1, and a synthetic DuckDB at real shape (2,500 nodes,
25,000 props, 20,000 edges, 37,500 chunks).

| claim | verdict | number |
|---|---|---|
| `model_construct` gives total reads | confirmed | ~15 ms for a 2,500-doc pass |
| ruamel pre-parses dates | confirmed, worse | a `datetime` field receives **four** Python types |
| `{**CommentedMap}` destroys data | qualified | top-level comments lost; key order survives |
| `create` returns a URI the graph lacks | confirmed, wider | any padded digit id |
| recompute derived relations per write | confirmed viable | **10.6 ms** at full scale |
| views can replace physical tables | qualified | correct; 2–3×; O(page) → O(N) |
| suite feedback loop | measured | 256.8 s, 70% idle wall-clock |

Two measurements overturned a conclusion:

- **The attack was wrong about materialization.** It argued per-write refresh reintroduces the
  O(vault) write profile. Measured: 10.6 ms for the join, the depth-8 containment closure and
  the broken-ref anti-join together, at full scale.
- **The attack was right about the mtime gate**, as above.

Caveats that constrain the deferred work:

- `model_construct` leaves a missing required field *absent*, not `None` — `hasattr` is False and
  attribute access raises. A total-read model needs an explicit sentinel per dropped field.
- `TypeAdapter(list[Sub])` names the bad item precisely but returns nothing, so 39 good
  statements are lost with the one bad entry. Survivor assembly needs per-item adapters — which
  is exactly the granularity `graph_statement_index.py:61-83` already has by hand.
- A `datetime`-declared field receives `date`, ruamel `TimeStamp`, `datetime`, or a quoted-string
  subclass depending on how the author spelled it. No single annotation works.

---

## The reframing

`graph_store_schema.py:163-170`, from a 2026-07-11 investigation:

> DuckDB's optimizer seq-scans a few-thousand-row table regardless (it won't use them at this
> scale) … The real fix for the O(n²) reindex was making per-write / boot / reconcile all use
> `index_vault(changed_only=True)`; indexing was both useless and unsafe here.

**The performance problem was solved in July.** What remains is correctness. Every item in the
plan is ordered by how wrong the system is, not by how slow.

---

## What the repo's own records changed

Reading the tracker and the ADRs changed the plan more than any design did.

- **ADR 0032 settles the identity question in writing**: *"Numeric ids are padding-insensitive
  **everywhere**."* The padded-URI divergence is a bug against a recorded decision, not a design
  choice. No ADR is needed to fix it.
- **ADR 0030 removed a proposal of my own**: the resolver is *"exact-match and never auto-resolves
  ambiguity."* An alias table letting padded ids resolve without migration would contradict it —
  and would produce exactly the `broken_ref` wave the attack predicted.
- **`a2kay-bhi` is a prerequisite nobody's sweep found.** `upsert_edge` never dedupes a bound
  edge, because `target_name_text` is NULL and SQL treats NULLs as distinct in a UNIQUE
  constraint. It is latent only because `index_vault` deletes edges before re-emitting. Any
  change that stops deleting makes it live.
- **`a2kay-vli` queues `core/schema/coerce.py` for promotion into `lean-wire`**, so any design that
  deletes it contradicts the ledger.
- **`yaml_merge.merge_into` needs a complete payload.** Verified: passing a patch returns a
  document containing only the patch. Used correctly it preserves leading comments, per-key
  trailing comments, nested comments and key removal.

---

## Deferred, with triggers

| deferred | trigger |
|---|---|
| Compiled per-type pydantic models | A second consumer needs typed frontmatter. Cost is not the blocker (~15 ms/vault); the four date types and the `list[object]` granularity are |
| Materialized derived relations | Read path goes hot, or node count passes ~25k. Refresh is 10.6 ms; views cost 2–3× and turn O(page) into O(N). LEFT JOIN pivot, never correlated subqueries |
| `WritePlan` + two-phase applier | A third write shape appears. Note `write_guard.py:70-75`: the `if_version` read-check-write must be **inside** the lock, so a plan computed outside it is a TOCTOU |
| Generated verb surface and job `ctx` | The ctx divergence bites a second time |
| Facts-not-columns | Only alongside materialization |
| Datalog / SQL derivation strata | The ontology would have to be projected into DuckDB first. Revisit if the derived-facts layer passes ~20 rules |

## Rejected outright

- **Event sourcing machinery** — the log already exists and is git over the vault.
- **Full nanopass with an IR per stage** — nine stages over two real shapes is ceremony without a
  guarantee; the ICFP 2013 follow-up is candid that the IR zoo needs macro-generated traversals.
- **A new plugin framework** — `services/enrichers/__init__.py` is already the right shape
  (Protocol, registry, activation predicate, purity by construction) with two registrations.
  Generalize that; do not invent a second mechanism.
- **Boot errors as the enforcement posture** — `owner_daemon.py:249-256` has a capped restart
  budget and the menubar surfaces one glyph. On a personal daily driver a config typo must fail
  `just check`, not park the server.
- **An alias table for reference spellings** — contradicts ADR 0030.
- **Golden / snapshot testing** — the suite deliberately has none.
