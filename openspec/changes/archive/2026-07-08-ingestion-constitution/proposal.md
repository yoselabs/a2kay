## Why

a2kay tells an ingesting agent how to structure knowledge through two layers today:
**validation** (blocking, mechanical — required fields, enums, type coercion) and
**ontology guidance** (advisory, per-type — `when_to_use`, field descriptions, surfaced
in both `intro` and `ontology.describe`). Neither can hold a *cross-cutting judgment
rule* that belongs to a primitive rather than a type — e.g. "confidence never becomes
basis" or "a temporal qualifier folds into `content` until a field exists." These are the
rules the companies pilot froze; they span every subject kind that carries `statements`,
so they have no home. They are advisory **by nature**: anything mechanically checkable is
already validation, so a judgment rule can only be *surfaced*, never *enforced*. This is
step 6 (final) of the structured-knowledge-ingestion sequence (design D6).

## What Changes

- Add the **ingestion constitution**: a prose artifact at `.a2kay/constitution.md`
  (indexer-skipped, git-committed, NOT an ontology entity — same treatment as
  `context.distilled.md` and `.a2kay/feedback/`). It is the living home for cross-cutting
  ingestion judgment rules that bind all future entities.
- **Headings are scope keys.** Each `##` section is keyed by a scope: a field name
  (`statements`, `strength`) or `global`. This is prose with just-enough structure — no
  rule schema, no registry — so a rule can be delivered to exactly the ingest where it
  applies via heading-matching.
- **Two-surface delivery, reusing existing advisory channels:**
  - `intro` gains a `constitution` section: the `global` rules + the list of scope
    headings (the spine an agent reads at connect-time).
  - `ontology.describe(type)` gains a `constitution` field: the `global` section plus any
    section whose heading matches a field the type declares — the scoped slice, delivered
    at the moment of ingest (the same place `when_to_use` already fires).
- **Seed the artifact** with the pilot's two frozen rules under `## statements`
  (confidence-never-becomes-basis; temporal-qualifier-folds-into-content) and an empty
  `## global` placeholder. Bootstrap packs ship the seed file so a fresh vault starts with
  it (like the ontology seed).
- **Accrual is deferred, not designed away.** The constitution is human-gated prose
  (edited like the profile kernel, never auto-mutated). The automatic "friction →
  proposed rule" triage is a later marriage with `add-feedback-loop` (the capture edge);
  this change lands the artifact + surfacing + seed only.
- No new MCP verb and no change to the frozen tool count: `constitution` is a new
  *section*/*field* on the existing `intro` and `describe` verbs.

## Capabilities

### New Capabilities
- `ingestion-constitution`: the `.a2kay/constitution.md` prose artifact, its
  heading-as-scope-key format, the seed rules, the read service that parses it into
  `global` + scoped sections, and the surfacing contract (what `intro` shows vs what
  `describe` shows).

### Modified Capabilities
- `discovery-handshake`: the `intro` section taxonomy adds a `constitution` section
  (`global` rules + scope-heading spine).
- `ontology-engine`: `ontology.describe(type)` adds a `constitution` field (the `global`
  section + sections whose heading matches a field the type declares).

## Impact

- **New:** `.a2kay/constitution.md` (vault artifact, seeded by bootstrap packs);
  a constitution read/parse service; a discovery `constitution_section`; a `constitution`
  field on `TypeDescription`.
- **Modified:** `MetaRouter.intro` (new section), `OntologyRouter.describe` (new field),
  the discovery section taxonomy (`_ALL_SECTIONS`), the bootstrap pack payload.
- **Unchanged:** the frozen MCP surface (no new verb), validation (the constitution never
  blocks a write), the graph/search indexes (the file is indexer-skipped).
- **Sequenced after:** `add-feedback-loop` for the auto-triage accrual (out of scope here).
