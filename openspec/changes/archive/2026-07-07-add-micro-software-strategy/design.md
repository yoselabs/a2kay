# Design — micro-software decomposition & the primitive shelf

## 1. The method

**Micro-software** = a *thin, deep* module that lets a2kay **stop caring** about a substrate quirk.
Thin surface, deep guts: a neutral interface + per-backend translation + graceful degradation, so
a2kay's domain code never learns which LLM / which converter / which git command is underneath.

### The stop-caring litmus

```
Does a2kay's DOMAIN legitimately NOT WANT TO CARE about this?
   YES → micro-software. Hide it. The caring is substrate-tax, not product.
   NO  → it's the PRODUCT. a2kay cares on purpose. Keep it in a2kay.
```

The archetype is `anyllm`: a2kay's jobs should say `llm.complete(messages, cache=[...])` and be
blind to the provider. The counter-example is `pathpattern`: the path *grammar* is a2kay's identity
— it cares on purpose — so the reversible-matching machinery does not cleanly leave.

### Two justifications, either sufficient

Reuse and simplification are **independent** reasons to extract; earlier framing wrongly gated
everything on reuse.

```
① REUSE          another consumer will use it   → value accrues ELSEWHERE
② SIMPLIFICATION hiding it makes a2kay simpler   → value accrues HERE, at n=1
```

The primary value (Ousterhout) is complexity management *within one program*; reuse is a bonus.

### The deep-module guardrail

Simplification is real **only if the extracted module is DEEP** (interface ≪ implementation).
A shallow extraction at n=1 adds a boundary without hiding complexity — negative value, the wrong
abstraction (Metz: "duplication is far cheaper than the wrong abstraction"). Corollary:

> Extraction simplifies a2kay in proportion to how **entangled** the quirk currently is with domain
> code — not how quirky it is in isolation. Something already in a tidy module gains nothing from a
> new boundary; something smeared through a domain file gains a lot.

### The line (entanglement × reuse)

```
                    TANGLED into domain code        ALREADY isolated (own module)
   HIGH reuse    │ published package NOW           │ publish for others; low urgency
   LOW reuse     │ EXTRACT for SIMPLIFICATION      │ DON'T — already hidden; extraction
                 │ (git-sync, yaml→jsonschema,     │ = pure relocation cost
                 │  mdfile)                        │ (schedule, dirtrust, pathpattern)
```

### Build-vs-adopt is a hard gate

Before authoring a micro-software, check whether a maintained library already does it — and whether
adopting actually wins (weight vs. what's saved). Nearly every substrate candidate here came back
**BUILD** (the ecosystem genuinely lacks the specific shape); the one clean **ADOPT** was
HTTP-to-a-provider (the official `anthropic` SDK). Pattern observed: hand-rolling *HTTP to a
provider* was over-DIY; hand-rolling *process / subprocess / scheduling* was not — every adopt
temptation there (APScheduler, litellm, griffe) lost on inspection.

### The design law for the "any-*" tier

Every "stop caring which backend" library has two boundaries:

```
COMPUTE (complete / embed / convert)              → clean & swappable → HIDE IT FULLY
STATE   (cache lifecycle / stored-index dim / …)  → leaky             → SURFACE IT, degrade honestly

anyllm   → coarse cache_hint (don't model Gemini's cache-object lifecycle)
anyembed → (model_id, dim) so the index rebuilds on mismatch, not silently corrupts
convert-md → the fidelity grade (don't pretend all conversions are equal)
```

A T1 library that hides its state boundary is a silent-corruption footgun, not an abstraction.

## 2. The tier model

```
T3  PRODUCT      a2kay — ontology · MCP verbs · discovery/intro/meta · KB policy
      │ goal: sit at T3, touch nothing below T2 directly. Every reach into a raw
      │ substrate (a cache dict, a git string, a torch call, an HNSW pragma) is a tier violation.
T2  COMPOSITES   md-search · md-graph — opinionated orchestration of lower tiers (separate composites)
T1  "any-*"      anyllm · anyembed · vectorstore · convert-md · git-sync · mdfile
      │ (yaml→jsonschema was here; §2.2 verified it stays INLINE — a shallow extraction)
      │ where value concentrates; the design law lives here
T0  PRIMITIVES   chunk · pathpattern · schedule · dirtrust · events · write_guard · atomic-write
```

Extract **top-down in value, bottom-up in dependency**: pull the T1 seams with a real axis of
change; let T0 primitives ride along with whoever needs them; defer T2 composites until a second
consumer exists.

### Graduation to `packages/` — the in-repo modules and their gates

Extraction has **two stages**, and conflating them causes premature packages. Stage 1 (*in-repo
module*) buys the **simplification** — the quirk leaves the domain file, hidden behind a thin seam
with a test-enforced boundary. That value lands at n=1. Stage 2 (*own `packages/` member*) buys only
**reuse-elsewhere**, and its gate is a **real second consumer** — never a guess. A module can sit
correctly at stage 1 indefinitely; moving it to `packages/` makes a2kay *no simpler*.

The extra gate for stage 2: a `packages/*` member may not import `a2kay.*` (the convert-md AST rule).
So a candidate is package-*ready* only once its last a2kay coupling is severed — and severing it
before a second consumer exists is itself a premature boundary (it complicates a2kay for no gain).

| module | tier | stage | last a2kay coupling | graduation gate |
|---|---|---|---|---|
| `convert_md` | T1 | **package** ✓ | none (AST-guarded) | — (already graduated; the reference) |
| `anyllm` | T1 | **package** ✓ | none (AST-guarded) | — (graduated; a2kay keeps a registry+error-translation seam) |
| `anyembed` | T1 | **package** ✓ | none (AST-guarded) | — (graduated; owns torch/transformers/numpy; a2kay keeps model choice + translation) |
| `git_porcelain` | T1 | **package** ✓ | none (AST-guarded) | — (graduated; owns its `GitError`; a2kay `_write` translates at the seam) |
| `duckdb_sidecar` | T0 | in-repo | none (stdlib + `duckdb`) | a 2nd consumer, or a `packages/*` member needs DuckDB |
| `atomic_io` | T0 | in-repo | none (stdlib) | a 2nd consumer, or the `mdfile` package needs it |
| `managed_region` | T0 | in-repo | none (stdlib) | a 2nd consumer (direnv/terraform-style managed-block user) |

The rule of thumb: **let the second consumer pull the module out.** Until then, in-repo is the honest
home, and the simplification is already banked.

## 3. Disposition (the software tree)

| candidate | tier | verdict | why | evidence |
|---|---|---|---|---|
| convert-md | T1 | **build · reuse** | cross-vendor fallback + model-free fidelity grade ship nowhere; Docling loses both + forces torch | prior-art agent + sources |
| anyllm | T1 | **build · reuse** ✓ graduated | 2 proven backends (claude -p + api) → `packages/anyllm/`; a2kay keeps a registry+translation seam | `extract-anyllm` |
| anyembed | T1 | **build · reuse** ✓ graduated | local BGE embedder → `packages/anyembed/` (owns torch/transformers/numpy); surfaces `(model_id, dim)`; a2kay keeps model choice + error translation | `extract-anyembed` |
| vectorstore | T1 | **keep + wrap** | keep DuckDB (one-engine invariant); RRF is 6 trivial lines; lancedb is the pre-committed migration trigger at ~10⁵ chunks | prior-art agent + sources |
| mdfile | T1 | **build · simplify** | atomic-write + canonical-hash if-match exist nowhere; `python-frontmatter` regresses (strips comments, re-sorts keys) | prior-art agent |
| git-sync | T1 | **build · simplify** ✓ graduated | ~15 porcelain fns → `packages/git-porcelain/`; sync.py = pure policy + `_write` error-translation seam; keep shelling out | `extract-git-porcelain` → `graduate-git-porcelain` |
| yaml→jsonschema | ~~T1~~ | ~~build · simplify~~ → **keep inline** ✓ verified | the coercion is ~12 lines with one caller — a *shallow* extraction fails the deep-module test; not smeared | live build-vs-adopt (§2.2) |
| chunk / pathpattern / schedule / dirtrust / events / write_guard | T0 | **ride-along / keep inline** | already isolated, n=1 → extraction is pure relocation | sweep |
| DuckDBSidecar | helper | **thin helper** | connection/schema lifecycle across 4 stores (~15–25 LOC); **not** a lifecycle base | pressure-test |
| anyrerank | T1 | **future slot** | completes the AI-provider trio when reranking/graph-boost lands | — |

### Rejected abstractions (decision record)

- **derived-index** (a `DerivedIndex` base over graph+search+audit) — the materialized-view
  lifecycle holds for **exactly one** store (graph). Search has no reconcile/content-hash; audit is
  an append-only decorator sink with no source and no rebuild. Shared surface is ~5–8% (DuckDB
  connection). A base would be shallow/leaky (stubs + capability flags) and net **negative** LOC.
  Rule-of-**one**, three independent axes of change → keep three modules; take only the thin
  `DuckDBSidecar` connection helper.
- **litellm** — heavy; can't speak the `claude -p` subscription path or load an in-process torch
  model; its "unified" caching is Anthropic-flavored syntax passthrough, not neutral semantics.
- **mdstore ODM** (generic ontology-driven markdown ODM) — that's the *product*, not a library.
- **`a2kit_extra`** — a junk-drawer name attracts junk; a2kit-shaped gaps upstream into a2kit
  (which we own), they do not become a package.

### Latent bugs found (fix downstream, correctness-first)

```
① ontology_store._persist writes non-atomically (open('w')+dump) while claiming to be the single
   writer → a crash mid-write corrupts a type definition. Fixed by mdfile / atomic-write.
② llm-adapter (anthropic_api) marks errors retryable=True but no caller retries → transient
   500s/overloads fail hard. Fixed by adopting the official anthropic SDK.
③ search vec query uses array_cosine_similarity ... ORDER BY DESC, which does NOT use the HNSW
   index (that needs distance ASC). So the HNSW index is never queried, and the
   hnsw_enable_experimental_persistence flag (docs: index data-loss/corruption on unclean
   shutdown) is paid for nothing. Drop both; brute-force scan is sub-ms at personal-KB scale.
```

### Build-vs-adopt cross-check (task 2.2) — one held, one flipped

The two verdicts that were *reasoned, not live-verified* were cross-checked with dedicated
prior-art agents (installed-stack + live PyPI/docs) before they could harden:

- **git-sync → BUILD confirmed (held).** pygit2 (1.19.3) and dulwich (1.2.10) both bypass the git
  binary and therefore the user's **credential helper + SSH agent** (dulwich has no credential-helper
  support at all — open issue #873); adopting either forces a2kay to *reimplement the auth it gets
  free* from the reference implementation the user already configured. GitPython (3.1.50) is itself a
  subprocess wrapper, in maintenance mode, documented to hang on credential-helper repos — the exact
  hang a2kay already neutralizes with `GIT_TERMINAL_PROMPT=0`. Shelling to the binary wins on
  credential/config fidelity. The extraction keeps `_git_env` hardening *inside* the module; conflict
  *reading* (`git show :2:`) moves, conflict *interpretation* (path→node) stays a2kay's.
- **yaml→jsonschema → FLIPPED to keep-inline.** The premise ("smeared across the validation core")
  did not survive inspection: there is exactly **one** native-type collision class (date/datetime vs
  string fields), handled by a ~12-line, single-caller, already-localized helper
  (`_normalize_for_jsonschema`). Extracting it is a *shallow* extraction — interface cost for no
  hidden complexity (fails the deep-module guardrail). No library ADOPT (pydantic/yamale/strictyaml
  all replace more than they save; no lib owns a2kay's coerce-policy). The only lib move is
  `jsonschema`'s own `TypeChecker.redefine` (no new dep, deletes the walk) and it is a **wash** —
  take it only for the marginal line/alloc savings, never as a module. **Leave inline.**

The flip is the cross-check earning its keep: a "build · simplify" that looked right on the sweep was
a shallow extraction on inspection. The deep-module guardrail is the thing that caught it.

## 4. The primitive shelf

The shelf is the *process* half of the strategy (the tree is the snapshot). It fixes both failure
modes at once: premature abstraction (extract at n=1 on a guess) and permanent duplication (never
notice the 3rd copy). By the 3rd real use, the variation across sites is visible, so the abstracted
commonality is the one that *actually* exists.

### Lifecycle

```
1st use  →  write it inline. Do NOT name it.
2nd use  →  SHELVE: name + BOTH call sites + the stop-caring line. Do NOT extract.
3rd use  →  PROMOTE-REVIEW: extract into a T0/T1 module, refactoring all sites together
            (a trigger for a decision, not an auto-extract — confirm deep + shape clear).

born-now (skip the shelf):  fixes a bug  |  deep + obvious external reuse
eviction:  sat at 2 while the two uses DIVERGED → drop it (coincidence, not a primitive).
```

Recording **call sites** is load-bearing: promotion refactors every site at once.

### Seed contents (current)

```
BORN NOW
  atomic-write   tempfile→fsync→os.replace   frontmatter_io HAS · ontology_store LACKS (bug ①)  → via mdfile
  managed-region idempotent sentinel block + neutralize   projection.py   deep + external reuse (direnv/terraform)

SHELVED (count = 2, watched, not extracted)
  eventlog       append-only DuckDB + JSON payload log   audit_store · jobs/history   → folds into DuckDBSidecar
  json-coerce    Path→str / isoformat for JSON columns   audit_store · jobs/history   → too tiny; maybe never

WATCH (count = 1)
  rank-fusion    reciprocal rank fusion k=60   query.py
  procrun        subprocess + timeout + rlimit + sentinel-marked stdout   runner.py / jobsdk (tangled w/ trust)
  redact         payload field redaction   audit_middleware

EVICTED
  canonhash      version.py + dirtrust both hash, but canonicalize DIFFERENTLY (file vs dir); the
                 shared core is just hashlib and the value is the per-use canonicalization → don't unify.
```

The `canonhash` eviction is the shelf earning its keep on day one: writing down both sightings is
exactly what exposed that the common part is trivial and the valuable part diverges.

## 5. Provenance

Two-lens sweep of all ~66 modules in `src/a2kay` plus targeted build-vs-adopt prior-art research
(≈18 read-only agents, verified against live PyPI/GitHub/docs). Every ambitious swing was tested to
a verdict, including the rejected `derived-index` base. This design is the durable record; the
`primitive-shelf` spec (authored at archive) is the durable process.
