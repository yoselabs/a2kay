# a2kay — K-migration readiness: ontology cleanup + non-destructive import

## 0. Scope

Captures the design thinking (explore session, 2026-07-07) that gates the **K→a2kay
migration pilot**. Not a change itself — the spine three concrete OpenSpec changes hang
off. K (`~/Documents/Knowledge`) stays canonical until the pilot proves out; only then
does K go read-only.

Decision rule the user set: **block the pilot on a clean, universal ontology.** a2kay must
be "great straight away" in its ontology, with no strings attached to Robin's K.

## 1. Readiness verdict — the engine is already decoupled

Confirmed against the code, not assumed:

- **Zero hardcoded kind names in the engine.** The only grep hits outside `bootstrap/`
  were false positives (the exported `project` *function* in `projection.py`, a sample
  job). Kinds are pure vault data.
- **Ontology is a seed, not a weld.** `install_bootstrap` (`app.py:96`) copies package
  ymls into the vault's `.a2kay/ontology/` (ADR 0014, travels with the vault). The engine
  reads the vault copy; the package is just the first-run seed.
- **Full ontology CRUD exists:** `ontology.register` (create a new kind), `update`
  (schema evolution), `delete_type`, `describe`, `list_types`, `validate_type`.

So the "power user talks to an AI agent and it builds their ontology" vision is
*architecturally already there*. What's missing is packaging + a clean default + an
empty-start path — three narrow gaps, not a rewrite.

### The three gaps

1. **No clean-slate init.** `install_bootstrap` *always* installs the full set. No
   "init empty" for the power user who wants to build ontology from zero via AI.
2. **Ontology verbs are CLI-only** (`surfaces=_CLI`). Local Claude Code can build
   ontology (drives the CLI); a remote claude.ai agent cannot. Deliberate safety choice
   today — flagged, not yet changed.
3. **The default set is K-shaped.** `research.yml`'s pattern is literally
   `Researches/{id}-{slug}/readme.md`; `{id}` (P###/R###) is `required: true`;
   `scoping_doc` is pure Robin presales. The *mechanism* is clean; the *default content*
   is Robin's flavor.

## 2. Resolution — kernel + distributable packs

The de-K-ification and the K migration pull against each other unless ontology is
**layered**. The distribution unit is an **ontology pack** (the user's own phrase:
"opinionated ontology which will evolve and *distribute*").

```
  NEUTRAL KERNEL (shipped default)  →  clean, universal, "great straight away"
        ▲                    ▲
   install pack         install nothing (clean-slate)
        │                    │
   ROBIN / K PACK        POWER USER builds via ontology.register + AI
   (K conventions live HERE, not in everyone's product)
```

- Shipped default gets clean (kernel only) → closes Gap 3.
- Clean-slate init = "install no pack" → closes Gap 1.
- **The K migration installs the "K pack"** → K's `scoping_doc`, the P### id scheme, and
  `company` live in *Robin's pack*, not the universal product. Migration and
  de-K-ification stop fighting.

### Kernel vs pack split (current read — confirm)

```
  KERNEL (universal default)         K PACK (Robin's flavor)
  ─────────────────────────         ───────────────────────
  note                              scoping_doc
  person                            company            (NEW — "necessary", K has it)
  project                           P###/R### id scheme (kernel ids become optional)
  artifact
  timeline
  research
  decision                          ← "we need it"; renamed from `adr` (source-and-decision-kinds)
```

Open / soft calls:
- **profile** — DROPPED from the migratable content kernel. But it's the agent-bootstrap
  identity substrate (ADR 0016) — "drop" means *not a shipped content type*, NOT remove
  the `intro`/identity plumbing. Confirm this reading.
- **adr** — **RESOLVED (source-and-decision-kinds):** the "borderline dev-flavored" concern
  was real; the kind was renamed to `decision` (same mechanics, domain-agnostic name) rather
  than left dev-flavored in kernel.
- Kernel `{id}` on project/person/research → **soften to optional** so `Projects/{slug}/`
  is legal for a fresh user; the P### requirement moves to the K pack.

### Folder → migration scope (locked this session)

```
  Researches/  → research   MIGRATE (pilot folder — most regular)
  Projects/    → project    MIGRATE
  People/      → person      MIGRATE
  Notes/       → note        MIGRATE
  Companies/   → company     MIGRATE (add kind to K pack)
  Journals/    → —           DEFER (becomes a first-class "create journal record" ability)
  References/  → —           DROP (not needed)
  Skills/      → —           DEFER (methodology, not content)
  Dashboards/ Processes/ Evolution/ → DROP now
  Calls/       → attachments PENDING queue (transcription gate — parked)
  Untitled*.md → —           FILTER OUT (junk)
```

## 3. Non-destructive, replay-safe migration (the manifest pattern)

Constraint the user set: **never re-pay for the AI, never create dupes, never lose
already-migrated data even if a2kay has a bug.** And — deterministic-only import won't
work; data needs AI *preparation and judgment*.

Untangle the one fear into three operations — only one is expensive:

```
  re-IMPORT  = re-read K + re-run AI decisions      EXPENSIVE, non-deterministic — never repeat
  re-WRITE   = re-emit entities from frozen decisions  cheap, deterministic, idempotent — safe
  re-INDEX   = rebuild graph/search from .md files     already cheap & safe (derived data)
```

So the whole problem reduces to: **spend the AI once, freeze its output, make everything
downstream deterministic + idempotent.** The AI is a compiler front-end; its output is an
intermediate artifact; a dumb back-end writes.

```
  K files ─[ AI PREP: classify kind · map frontmatter · resolve [[links]] ·
             clean body · assign id · decide edge cases ]                     expensive, ONCE
                 │
                 ▼
     ┌──────────────────────────────────────────────┐
     │  MIGRATION MANIFEST  (committed to git)        │  the durable decisions;
     │  one entry / source file:                       │  REVIEWABLE before write;
     │    source_path, source_hash →                   │  re-runnable for free
     │    target_kind, id, frontmatter, clean_body,    │
     │    relations, action(create|skip)               │
     └──────────────────────────────────────────────┘
                 │  cheap, deterministic, idempotent
                 ▼
     [ WRITER: upsert each entry keyed by source_path ]
                 │
                 ▼
        a2kay entities — each carries provenance (source_path + source_hash) in frontmatter
```

Properties this buys:

- **AI tokens spent once.** Manifest is committed. a2kay bug next week → re-run the
  *writer*, not the AI. Zero new tokens.
- **No dupes, ever.** Entity carries `source_path` as stable identity; the writer
  **upserts by that key**. Reuses a2kay's content-hash / `if_version` optimistic
  concurrency (ADR 0020 / R144) to skip entries whose `source_hash` is unchanged.
- **AI intelligence + deterministic replay** — not a choice between them. AI does the
  judgment; the judgment is frozen and replayed safely.
- **Cheap pilot iteration.** Run writer into a throwaway vault, inspect, `rm -rf`, re-run
  — all off the same manifest, no AI cost. Shakes out a2kay bugs *without* re-importing.
- **K keeps changing** → only `source_hash`-drifted files go back to the AI (a delta
  appended to the manifest), never a full re-import.

Default (confirm): **review-before-write** — the manifest is a gate you eyeball before it
touches the vault, not a write-through audit trail. Matches "make the decisions with AI."

The one genuinely new thing to build: the **manifest format + AI-prep pass + deterministic
writer**. Idempotent upsert, content-hash skip, and re-index safety already exist in a2kay.

## 4. Readiness = three blocks, then pilot

1. **Ontology cleanup** — kernel + pack mechanism; clean-slate init; soften kernel ids;
   `company` + `scoping_doc` + P### scheme into the K pack.
2. **Migration architecture** — manifest format, AI-prep pass, deterministic upserting
   writer, provenance frontmatter.
3. **Pilot** — migrate `Researches/` into a fresh a2kay vault + K pack; measure ontology
   fit, `[[link]]` resolution, id minting, and scale (~1000 entities = first real
   scale test); iterate off the frozen manifest. If clean → K goes read-only, migrate the
   rest folder by folder.

## 5. Open decisions (defaulted, awaiting confirm)

- One design doc vs three change proposals → **one spine doc (this), three changes.**
- Manifest = **review-before-write** (default) vs write-through-audit.
- `profile` = *not a shipped content kind* while identity plumbing stays (confirm).
- `adr` in kernel vs K pack (leaning kernel) → **RESOLVED:** stayed in kernel, renamed
  `decision` (source-and-decision-kinds).
- Gap 2 (ontology verbs on the MCP surface) — leave CLI-only for now? Not pilot-blocking.
